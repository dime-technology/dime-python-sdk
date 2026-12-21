import pytest
from dime_payments.data_objects import CancelledSchedules, CustomerRemovalResult, MessageResult
from tests.helpers import fake_client, sent_body

CUSTOMER_BODY = {
    'uuid': 'cust-uuid-1',
    'first_name': 'Jane',
    'last_name': 'Doe',
    'email': 'jane@example.com',
    'phone': '5555555555',
}


def customer_response():
    return {'status': 200, 'body': {'data': CUSTOMER_BODY}}


def test_list_returns_cursor_page():
    client, _ = fake_client([{
        'status': 200,
        'body': {'data': [CUSTOMER_BODY], 'meta': {}},
    }])
    page = client.customers.list('000010')
    assert len(page) == 1
    assert page.data[0].uuid == 'cust-uuid-1'


def test_show_maps_customer():
    client, _ = fake_client([customer_response()])
    customer = client.customers.show('000010', {'uuid': 'cust-uuid-1'})
    assert customer.first_name == 'Jane'
    assert customer.last_name == 'Doe'


def test_show_sends_filters_envelope():
    client, mock = fake_client([customer_response()])
    client.customers.show('000010', {'uuid': 'cust-uuid-1'})
    body = sent_body(mock)
    assert body.get('data', {}).get('sid') == '000010'
    assert body.get('filters', {}).get('uuid') == 'cust-uuid-1'


def test_create_maps_customer():
    client, _ = fake_client([customer_response()])
    customer = client.customers.create('000010', {'first_name': 'Jane', 'last_name': 'Doe', 'email': 'jane@example.com'})
    assert customer.uuid == 'cust-uuid-1'


def test_create_sends_data_envelope():
    client, mock = fake_client([customer_response()])
    client.customers.create('000010', {'first_name': 'Jane', 'last_name': 'Doe', 'email': 'jane@example.com'})
    body = sent_body(mock)
    assert body['data']['sid'] == '000010'
    assert body['data']['first_name'] == 'Jane'


def test_update_sends_data_and_filters():
    client, mock = fake_client([customer_response()])
    client.customers.update('000010', {'uuid': 'cust-uuid-1'}, {'first_name': 'Jane'})
    body = sent_body(mock)
    assert body['data']['sid'] == '000010'
    assert body['data']['first_name'] == 'Jane'
    assert body['filters']['uuid'] == 'cust-uuid-1'


def test_delete_returns_message():
    client, _ = fake_client([{'status': 200, 'body': {'data': {'message': 'Deleted'}}}])
    result = client.customers.delete('000010', {'uuid': 'cust-uuid-1'})
    assert result.message == 'Deleted'


def test_reads_whether_a_customer_is_off_the_list_and_none_when_the_api_does_not_say():
    client, _ = fake_client([
        {'status': 200, 'body': {'data': CUSTOMER_BODY | {'removed': True}}},
        {'status': 200, 'body': {'data': CUSTOMER_BODY | {'removed': False}}},
        customer_response(),
    ])
    assert client.customers.show('000010', {'uuid': 'a'}).removed is True
    assert client.customers.show('000010', {'uuid': 'b'}).removed is False
    assert client.customers.show('000010', {'uuid': 'c'}).removed is None


def test_list_sends_removed_false_rather_than_dropping_it():
    client, mock = fake_client([
        {'status': 200, 'body': {'data': [CUSTOMER_BODY | {'removed': False}], 'meta': {}}},
    ])
    page = client.customers.list('000010', {'removed': False})
    assert sent_body(mock) == {'data': {'sid': '000010'}, 'filters': {'removed': False}}
    assert page.data[0].removed is False


def test_delete_returns_what_the_removal_changed_and_is_still_a_message_result():
    client, mock = fake_client([{'status': 200, 'body': {'data': {
        'message': 'Customer removed successfully',
        'was_on_your_list': True,
        'cancelled': {'recurring_payments': 1, 'subscriptions': 0, 'recurring_invoices': 2},
    }}}])
    result = client.customers.delete('000010', {'uuid': 'cust-uuid-1'})
    assert isinstance(result, CustomerRemovalResult)
    assert isinstance(result, MessageResult)
    assert result.message == 'Customer removed successfully'
    assert result.was_on_your_list is True
    assert result.cancelled == CancelledSchedules(recurring_payments=1, subscriptions=0, recurring_invoices=2)
    assert mock.request.call_args.args[1].endswith('customer/delete')


def test_delete_reads_a_response_from_an_api_that_predates_the_new_fields():
    client, _ = fake_client([{'status': 200, 'body': {'data': {'message': 'Customer removed successfully'}}}])
    result = client.customers.delete('000010', {'uuid': 'cust-uuid-1'})
    assert result.message == 'Customer removed successfully'
    assert result.was_on_your_list is None
    assert result.cancelled is None


def test_restore_posts_the_filters_envelope_to_customer_restore():
    client, mock = fake_client([{'status': 200, 'body': {'data': {'message': 'Customer is already on your list.'}}}])
    result = client.customers.restore('000010', {'email': 'jane@example.com'})
    assert mock.request.call_args.args[0] == 'POST'
    assert mock.request.call_args.args[1].endswith('customer/restore')
    assert sent_body(mock) == {'data': {'sid': '000010'}, 'filters': {'email': 'jane@example.com'}}
    assert isinstance(result, MessageResult)
    assert result.message == 'Customer is already on your list.'


def test_create_carries_the_warnings_including_a_removed_customer_not_put_back():
    client, _ = fake_client([
        {'status': 200, 'body': {
            'data': CUSTOMER_BODY | {'removed': True},
            'warnings': {'removed': 'This customer is on your list as removed.'},
        }},
        customer_response(),
    ])
    removed = client.customers.create('000010', {'first_name': 'Jane'})
    fresh = client.customers.create('000010', {'first_name': 'John'})
    assert removed.removed is True
    assert removed.warnings == {'removed': 'This customer is on your list as removed.'}
    assert fresh.warnings == {}
