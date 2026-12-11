from typing import Any


class DimeException(Exception):
    """
    The base of every SDK error.

    ``error_code`` and ``retryable`` come from the API's ``data.code`` and
    ``data.retryable`` when it sends them (for example ``processor_unreachable``
    / ``True`` during a payment processor outage); ``error_code`` is ``None``
    and ``retryable`` is ``False`` when it does not, as older servers never do.
    """

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_body: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response_body: dict[str, Any] = response_body or {}
        data = self.response_body.get('data')
        data = data if isinstance(data, dict) else {}
        code = data.get('code')
        self.error_code: str | None = code if isinstance(code, str) and code else None
        self.retryable: bool = data.get('retryable') is True

    def get_status_code(self) -> int | None:
        return self.status_code

    def get_response_body(self) -> dict[str, Any]:
        return self.response_body

    def get_error_code(self) -> str | None:
        return self.error_code

    def is_retryable(self) -> bool:
        return self.retryable
