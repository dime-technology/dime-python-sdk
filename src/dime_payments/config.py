from __future__ import annotations

from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    import requests


class Config:
    DEFAULT_BASE_URL = 'https://app.dimepayments.com'
    VERSION = '1.10.0'

    def __init__(
        self,
        token: str,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        max_retries: int = 2,
        retry_base_delay: float = 0.5,
        session: 'requests.Session | None' = None,
        sleep: Callable[[float], None] | None = None,
        max_processor_retries: int = 0,
    ) -> None:
        """
        ``max_retries`` retries 429s, 5xx and network errors with backoff.

        ``max_processor_retries`` (default 0, off) retries a 503
        ``processor_unreachable`` (the payment processor could not be reached
        and nothing was sent), waiting the API's ``Retry-After`` (or the usual backoff without one; at most 60s)
        and resending the same ``Idempotency-Key``. A 502/504
        ``processor_no_answer`` is never retried, whatever either setting says.

        ``sleep`` replaces ``time.sleep`` for every retry wait (handy in tests).
        """
        self.token = token
        self.base_url = base_url
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self._session = session
        self._sleep = sleep
        self.max_processor_retries = max_processor_retries

    def base_uri(self) -> str:
        return self.base_url.rstrip('/') + '/api/'
