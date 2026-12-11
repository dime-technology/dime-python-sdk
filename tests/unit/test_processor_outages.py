import uuid
from typing import Any
from unittest.mock import MagicMock

import pytest

from dime_payments import (
    ApiException,
    Client,
    Config,
    ProcessorNoAnswerException,
    ProcessorUnreachableException,
    ServerException,
)
from tests.helpers import make_mock_response

UNREACHABLE_MESSAGE = 'The payment processor could not be reached. Nothing was sent; try again shortly.'
NO_ANSWER_MESSAGE = 'The payment processor did not answer. Check the transaction before retrying.'

TXN_RESPONSE = {'status': 200, 'body': {'data': {'transaction_status': 'Success', 'amount': '10.00'}}}


def unreachable(retry_after: str | None = '60') -> dict[str, Any]:
    return {
        'status': 503,
        'body': {'data': {'message': UNREACHABLE_MESSAGE, 'code': 'processor_unreachable', 'retryable': True}},
        'headers': {'Retry-After': retry_after} if retry_after is not None else {},
    }


def no_answer(status: int = 504) -> dict[str, Any]:
    return {
        'status': status,
        'body': {'data': {'message': NO_ANSWER_MESSAGE, 'code': 'processor_no_answer', 'retryable': False}},
    }


def outage_client(
    responses: list[dict[str, Any]],
    max_processor_retries: int = 0,
    max_retries: int = 2,
) -> tuple[Client, MagicMock, list[float]]:
    sleeps: list[float] = []
    session = MagicMock()
    session.request.side_effect = [
        make_mock_response(r['status'], r['body'], r.get('headers')) for r in responses
    ]
    config = Config(
        token='test-token',
        session=session,
        sleep=sleeps.append,
        max_retries=max_retries,
        max_processor_retries=max_processor_retries,
    )
    return Client(config), session, sleeps


def sent_keys(session: MagicMock) -> list[str | None]:
    return [(call.kwargs.get('headers') or {}).get('Idempotency-Key') for call in session.request.call_args_list]


def charge(client: Client, **kwargs: Any):
    return client.transactions.charge_ach('000010', {'amount': '10.00', 'routing_number': '123456789'}, **kwargs)


# Error mapping

def test_503_processor_unreachable_raises_processor_unreachable_exception():
    client, _, _ = outage_client([unreachable('60')])
    with pytest.raises(ProcessorUnreachableException) as exc_info:
        charge(client)
    e = exc_info.value
    assert str(e) == UNREACHABLE_MESSAGE
    assert e.status_code == 503
    assert e.get_error_code() == 'processor_unreachable'
    assert e.is_retryable() is True
    assert e.get_retry_after() == 60.0


def test_processor_unreachable_without_retry_after_has_none():
    client, _, _ = outage_client([unreachable(None)])
    with pytest.raises(ProcessorUnreachableException) as exc_info:
        charge(client)
    assert exc_info.value.get_retry_after() is None


@pytest.mark.parametrize('status', [504, 502])
def test_processor_no_answer_raises_processor_no_answer_exception(status):
    client, _, _ = outage_client([no_answer(status)])
    with pytest.raises(ProcessorNoAnswerException) as exc_info:
        charge(client)
    e = exc_info.value
    assert str(e) == NO_ANSWER_MESSAGE
    assert e.status_code == status
    assert e.get_error_code() == 'processor_no_answer'
    assert e.is_retryable() is False


@pytest.mark.parametrize('exception', [ProcessorUnreachableException, ProcessorNoAnswerException])
def test_outage_exceptions_are_still_server_and_api_exceptions(exception):
    response = unreachable() if exception is ProcessorUnreachableException else no_answer()
    client, _, _ = outage_client([response])
    with pytest.raises(exception) as exc_info:
        charge(client)
    assert isinstance(exc_info.value, ServerException)
    assert isinstance(exc_info.value, ApiException)


@pytest.mark.parametrize('status', [502, 503, 504, 500])
def test_outage_status_without_a_code_stays_a_plain_server_exception(status):
    client, _, _ = outage_client([{'status': status, 'body': {'message': 'Server Error'}}], max_retries=0)
    with pytest.raises(ServerException) as exc_info:
        charge(client)
    e = exc_info.value
    assert type(e) is ServerException
    assert e.get_error_code() is None
    assert e.is_retryable() is False


@pytest.mark.parametrize('status, code', [
    (503, 'processor_no_answer'),
    (504, 'processor_unreachable'),
    (500, 'processor_unreachable'),
])
def test_code_on_the_wrong_status_stays_a_plain_server_exception(status, code):
    client, _, _ = outage_client([{'status': status, 'body': {'data': {'message': 'x', 'code': code}}}], max_retries=0)
    with pytest.raises(ServerException) as exc_info:
        charge(client)
    assert type(exc_info.value) is ServerException
    assert exc_info.value.get_error_code() == code


# Retries

def test_processor_unreachable_is_not_retried_by_default():
    client, session, sleeps = outage_client([unreachable(), TXN_RESPONSE])
    with pytest.raises(ProcessorUnreachableException):
        charge(client)
    assert session.request.call_count == 1
    assert sleeps == []


def test_default_max_processor_retries_is_zero():
    assert Config(token='t').max_processor_retries == 0


def test_processor_unreachable_is_retried_with_the_same_key_when_enabled():
    client, session, sleeps = outage_client([unreachable('7'), unreachable('7'), TXN_RESPONSE], max_processor_retries=2)

    txn = charge(client, idempotency_key='order-1001-ach')

    assert txn.transaction_status == 'Success'
    assert sent_keys(session) == ['order-1001-ach'] * 3
    assert sleeps == [7.0, 7.0]


def test_processor_retry_wait_is_capped_at_sixty_seconds():
    client, _, sleeps = outage_client([unreachable('3600'), TXN_RESPONSE], max_processor_retries=1)
    charge(client)
    assert sleeps == [60.0]


def test_processor_retry_falls_back_to_exponential_backoff_without_retry_after():
    client, _, sleeps = outage_client(
        [unreachable(None), unreachable(None), unreachable(None), TXN_RESPONSE], max_processor_retries=3,
    )
    charge(client)
    assert sleeps == [0.5, 1.0, 2.0]


def test_processor_retry_backoff_without_retry_after_is_capped_at_sixty_seconds():
    sleeps: list[float] = []
    session = MagicMock()
    session.request.side_effect = [
        make_mock_response(503, unreachable(None)['body']),
        make_mock_response(503, unreachable(None)['body']),
        make_mock_response(200, TXN_RESPONSE['body']),
    ]
    client = Client(Config(
        token='test-token', session=session, sleep=sleeps.append, retry_base_delay=40.0, max_processor_retries=2,
    ))
    charge(client)
    assert sleeps == [40.0, 60.0]


def test_negative_retry_after_is_clamped_to_zero():
    client, _, sleeps = outage_client([unreachable('-5'), TXN_RESPONSE], max_processor_retries=1)
    charge(client)
    assert sleeps == [0.0]


def test_processor_retries_give_up_after_the_cap():
    client, session, sleeps = outage_client([unreachable(), unreachable(), unreachable(), TXN_RESPONSE], max_processor_retries=2)
    with pytest.raises(ProcessorUnreachableException):
        charge(client)
    assert session.request.call_count == 3
    assert len(sleeps) == 2


def test_processor_retries_are_counted_apart_from_max_retries():
    client, session, _ = outage_client([unreachable(), TXN_RESPONSE], max_processor_retries=1, max_retries=0)
    charge(client)
    assert session.request.call_count == 2


@pytest.mark.parametrize('status', [504, 502])
@pytest.mark.parametrize('max_processor_retries', [0, 3])
def test_processor_no_answer_is_never_retried(status, max_processor_retries):
    client, session, sleeps = outage_client(
        [no_answer(status), TXN_RESPONSE], max_processor_retries=max_processor_retries, max_retries=5,
    )
    with pytest.raises(ProcessorNoAnswerException):
        charge(client)
    assert session.request.call_count == 1
    assert sleeps == []


def test_plain_5xx_keeps_its_max_retries_behaviour():
    client, session, _ = outage_client([
        {'status': 503, 'body': {'message': 'Service unavailable'}},
        {'status': 504, 'body': {'message': 'Gateway timeout'}},
        TXN_RESPONSE,
    ])
    charge(client)
    assert session.request.call_count == 3


# Generated Idempotency-Key

def test_generates_a_key_for_a_post_without_one_when_retries_are_enabled():
    client, session, _ = outage_client([
        unreachable(), {'status': 200, 'body': {'data': {'id': 1, 'first_name': 'Jane'}}},
    ], max_processor_retries=1)

    client.customers.create('000010', {'first_name': 'Jane'})

    keys = sent_keys(session)
    assert len(keys) == 2
    assert keys[0] is not None
    assert str(uuid.UUID(keys[0])) == keys[0]
    assert keys[0] == keys[1]


def test_transaction_generated_key_is_reused_on_every_attempt():
    client, session, _ = outage_client([unreachable(), TXN_RESPONSE], max_processor_retries=1)
    charge(client)
    keys = sent_keys(session)
    assert keys[0] is not None
    assert keys[0] == keys[1]


def test_no_key_is_generated_when_retries_are_disabled():
    client, session, _ = outage_client([{'status': 200, 'body': {'data': {'id': 1, 'first_name': 'Jane'}}}])
    client.customers.create('000010', {'first_name': 'Jane'})
    assert sent_keys(session) == [None]


def test_no_key_is_generated_for_a_get():
    client, session, _ = outage_client([{'status': 200, 'body': {'data': {'transaction_status': 'Success'}}}], max_processor_retries=1)
    client.transactions.show('000010', {'transaction_info_id': 100001})
    assert sent_keys(session) == [None]


def test_multipart_upload_keeps_its_content_type_override_with_a_generated_key():
    client, session, _ = outage_client([{'status': 200, 'body': {'data': {'message': 'Uploaded'}}}], max_processor_retries=1)
    client.documents.upload('000010', 'Verification', [('statement.pdf', b'%PDF-1.4')])
    headers = session.request.call_args.kwargs['headers']
    assert headers['Content-Type'] is None
    assert 'Idempotency-Key' in headers
