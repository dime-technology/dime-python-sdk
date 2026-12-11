from __future__ import annotations

import time
import uuid
from typing import TYPE_CHECKING, Any

import requests

from ..exceptions.connection_exception import ConnectionException
from .error_handler import ErrorHandler

if TYPE_CHECKING:
    from ..config import Config

SDK_VERSION = '1.10.0'


class Transport:
    # The longest the SDK waits before retrying a processor outage, whatever
    # the API's Retry-After says.
    PROCESSOR_RETRY_MAX_DELAY = 60.0

    def __init__(self, config: Config) -> None:
        self._config = config
        if config._session is not None:
            self._session = config._session
        else:
            self._session = requests.Session()
            self._session.headers.update({
                'Authorization': f'Bearer {config.token}',
                'Accept': 'application/json',
                'Content-Type': 'application/json',
                'X-Dime-Sdk': f'dime-python-sdk/{SDK_VERSION}',
            })

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
        files: list[tuple[str, tuple[str, bytes, str]]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """
        Send a request and return the decoded JSON body.

        ``body`` is sent as JSON, unless ``files`` is given: then the request is
        ``multipart/form-data``, with ``body`` flattened into bracketed form fields
        (``data[sid]``) and each ``(field, (filename, content, content_type))`` in
        ``files`` attached as a file part.

        ``headers`` are added to this request only, and are sent unchanged on
        every automatic retry of it.

        A payment processor outage is retried apart from ``max_retries``: a 503
        ``processor_unreachable`` (nothing was sent) up to
        ``max_processor_retries`` times, off by default; a 502/504
        ``processor_no_answer`` (it may have gone through) never. With processor
        retries on, a POST or PATCH sent without an ``Idempotency-Key`` gets a
        generated one, so every attempt carries the same key.
        """
        url = self._config.base_uri() + path.lstrip('/')

        if (
            self._config.max_processor_retries > 0
            and method.upper() in ('POST', 'PATCH')
            and not any(name.lower() == 'idempotency-key' for name in (headers or {}))
        ):
            headers = (headers or {}) | {'Idempotency-Key': str(uuid.uuid4())}

        params = {k: v for k, v in (query or {}).items() if v is not None} or None

        payload: dict[str, Any]
        if files is None:
            payload = {'json': body or None}
        else:
            # Dropping the session's JSON Content-Type lets requests set the
            # multipart one, boundary included.
            payload = {
                'data': self._form_fields(body or {}),
                'files': files,
                'headers': {'Content-Type': None},
            }

        if headers:
            payload['headers'] = payload.get('headers', {}) | headers

        attempt = 0
        processor_attempt = 0

        while True:
            try:
                response = self._session.request(
                    method.upper(),
                    url,
                    params=params,
                    timeout=self._config.timeout,
                    **payload,
                )
            except requests.exceptions.RequestException as exc:
                if attempt < self._config.max_retries:
                    self._do_sleep(self._config.retry_base_delay * (2 ** attempt))
                    attempt += 1
                    continue
                raise ConnectionException(f'Could not reach the Dime API: {exc}') from exc

            outage = ErrorHandler.response_processor_outage(response)
            if outage == ErrorHandler.PROCESSOR_UNREACHABLE:
                if processor_attempt < self._config.max_processor_retries:
                    self._do_sleep(self._processor_retry_delay(processor_attempt, response))
                    processor_attempt += 1
                    continue
            elif outage is None and (
                response.status_code == 429 or response.status_code >= 500
            ) and attempt < self._config.max_retries:
                self._do_sleep(self._retry_delay(attempt, response))
                attempt += 1
                continue

            ErrorHandler.check(response)
            return response.json()

    def _form_fields(self, values: dict[Any, Any], prefix: str = '') -> list[tuple[str, str]]:
        """Flatten nested values into the bracketed field names PHP parses into arrays."""
        fields: list[tuple[str, str]] = []
        for key, value in values.items():
            name = f'{prefix}[{key}]' if prefix else str(key)
            if value is None:
                continue
            if isinstance(value, dict):
                fields.extend(self._form_fields(value, name))
            elif isinstance(value, (list, tuple)):
                fields.extend(self._form_fields(dict(enumerate(value)), name))
            elif isinstance(value, bool):
                fields.append((name, '1' if value else '0'))
            else:
                fields.append((name, str(value)))
        return fields

    def _retry_delay(self, attempt: int, response: Any) -> float:
        retry_after = response.headers.get('Retry-After')
        if retry_after:
            try:
                return float(retry_after)
            except (ValueError, TypeError):
                pass
        return min(self._config.retry_base_delay * (2 ** attempt), 30.0)

    def _processor_retry_delay(self, attempt: int, response: Any) -> float:
        """
        The API's Retry-After, or the usual exponential backoff when it sends
        none; either way at most PROCESSOR_RETRY_MAX_DELAY.
        """
        retry_after = ErrorHandler.retry_after(response)
        if retry_after is None:
            retry_after = self._config.retry_base_delay * (2 ** attempt)
        return min(max(retry_after, 0.0), self.PROCESSOR_RETRY_MAX_DELAY)

    def _do_sleep(self, seconds: float) -> None:
        if self._config._sleep is not None:
            self._config._sleep(seconds)
        else:
            time.sleep(seconds)
