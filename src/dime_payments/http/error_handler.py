from typing import Any

from ..exceptions import (
    ApiException,
    AuthenticationException,
    IdempotencyException,
    NotFoundException,
    PermissionDeniedException,
    ProcessorNoAnswerException,
    ProcessorUnreachableException,
    RateLimitException,
    ServerException,
    ValidationException,
)


class ErrorHandler:
    PROCESSOR_UNREACHABLE = 'processor_unreachable'
    PROCESSOR_NO_ANSWER = 'processor_no_answer'

    @staticmethod
    def check(response: Any) -> None:
        status: int = response.status_code
        if 200 <= status < 300:
            return

        try:
            body: dict[str, Any] = response.json()
            if not isinstance(body, dict):
                body = {}
        except Exception:
            body = {}

        if status in (409, 422):
            # Only the Idempotency-Key refusals; other 409s (a duplicate
            # merchant) and 422s keep their usual mapping.
            msg = ErrorHandler._message(body)
            if msg is not None and 'Idempotency-Key' in msg:
                raise IdempotencyException(msg, status_code=status, response_body=body)

        if status in (400, 422):
            errors = body.get('errors')
            if isinstance(errors, dict):
                raise ValidationException('Validation failed', status_code=status, response_body=body, errors=errors)
            message = body.get('message')
            if isinstance(message, dict):
                raise ValidationException('Validation failed', status_code=status, response_body=body, errors=message)
            msg = ErrorHandler._message(body) or f'Validation failed ({status})'
            raise ValidationException(msg, status_code=status, response_body=body)

        if status == 401:
            msg = ErrorHandler._message(body) or 'Unauthenticated'
            raise AuthenticationException(str(msg), status_code=status, response_body=body)

        if status == 403:
            data_section = body.get('data') or {}
            msg = (
                body.get('message')
                or (data_section.get('message') if isinstance(data_section, dict) else None)
                or 'Forbidden'
            )
            raise PermissionDeniedException(str(msg), status_code=status, response_body=body)

        if status == 404:
            data_section = body.get('data') or {}
            msg = (
                body.get('message')
                or (data_section.get('message') if isinstance(data_section, dict) else None)
                or 'Not found'
            )
            raise NotFoundException(str(msg), status_code=status, response_body=body)

        if status == 429:
            msg = ErrorHandler._message(body) or 'Too many requests'
            raise RateLimitException(
                str(msg), status_code=status, response_body=body, retry_after=ErrorHandler.retry_after(response),
            )

        if status >= 500:
            msg = ErrorHandler._message(body) or 'Server error'
            outage = ErrorHandler.processor_outage(status, body)
            if outage == ErrorHandler.PROCESSOR_UNREACHABLE:
                raise ProcessorUnreachableException(
                    str(msg), status_code=status, response_body=body, retry_after=ErrorHandler.retry_after(response),
                )
            if outage == ErrorHandler.PROCESSOR_NO_ANSWER:
                raise ProcessorNoAnswerException(str(msg), status_code=status, response_body=body)
            raise ServerException(str(msg), status_code=status, response_body=body)

        msg = ErrorHandler._message(body) or f'HTTP {status}'
        raise ApiException(str(msg), status_code=status, response_body=body)

    @staticmethod
    def processor_outage(status: int, body: Any) -> str | None:
        """
        ``processor_unreachable`` for a 503 carrying that code, ``processor_no_answer``
        for a 502 or 504 carrying that one, otherwise ``None`` (a plain server
        error, as every outage was before the API sent these codes).
        """
        data_section = body.get('data') if isinstance(body, dict) else None
        code = data_section.get('code') if isinstance(data_section, dict) else None
        if status == 503 and code == ErrorHandler.PROCESSOR_UNREACHABLE:
            return ErrorHandler.PROCESSOR_UNREACHABLE
        if status in (502, 504) and code == ErrorHandler.PROCESSOR_NO_ANSWER:
            return ErrorHandler.PROCESSOR_NO_ANSWER
        return None

    @staticmethod
    def response_processor_outage(response: Any) -> str | None:
        """:meth:`processor_outage` for a raw response, whose body may not be JSON."""
        if response.status_code not in (502, 503, 504):
            return None
        try:
            body = response.json()
        except Exception:
            return None
        return ErrorHandler.processor_outage(response.status_code, body)

    @staticmethod
    def retry_after(response: Any) -> float | None:
        """The ``Retry-After`` header in seconds, or ``None`` when absent or not a number."""
        header = response.headers.get('Retry-After')
        if not header:
            return None
        try:
            return float(header)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _message(body: dict[str, Any]) -> str | None:
        """The API's error message, which it sends either at the top level or under ``data``."""
        message = body.get('message')
        if isinstance(message, str) and message:
            return message
        data_section = body.get('data')
        if isinstance(data_section, dict):
            nested = data_section.get('message')
            if isinstance(nested, str) and nested:
                return nested
        return None
