from typing import Any

from .api_exception import ApiException
from .server_exception import ServerException


class ProcessorUnreachableException(ServerException, ApiException):
    """
    HTTP 503 with ``error_code`` ``processor_unreachable``: the payment processor
    could not be reached, and the request was never sent to it.

    Nothing was charged, refunded or voided, so it is safe to retry, with the
    same ``Idempotency-Key`` too (the API frees the key on this answer).
    ``retry_after`` is the API's ``Retry-After`` in seconds, ``None`` if absent.
    Set ``Config(max_processor_retries=...)`` to have the SDK retry it for you.

    It is also a :class:`ServerException`, which is what this outage raised
    before 1.10.0, so existing handlers still catch it.
    """

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_body: dict[str, Any] | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message, status_code, response_body)
        self._retry_after = retry_after

    def get_retry_after(self) -> float | None:
        return self._retry_after
