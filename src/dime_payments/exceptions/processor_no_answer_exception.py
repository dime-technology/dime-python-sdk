from .api_exception import ApiException
from .server_exception import ServerException


class ProcessorNoAnswerException(ServerException, ApiException):
    """
    HTTP 504 (timed out) or 502 with ``error_code`` ``processor_no_answer``: the
    request reached the payment processor, but no answer came back.

    The payment MAY have gone through. Check the transaction (for example with
    ``transactions.list``) before retrying. The SDK never retries this on its
    own, whatever the config. Retrying with the same ``Idempotency-Key``
    returns this same stored answer rather than sending the payment again;
    retrying with a new key can charge twice.

    It is also a :class:`ServerException`, which is what this outage raised
    before 1.10.0, so existing handlers still catch it.
    """
