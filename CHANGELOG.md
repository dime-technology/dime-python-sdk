# Changelog

Notable changes to the Dime Payments Python SDK. Earlier releases are described on the
[GitHub releases page](https://github.com/dime-technology/dime-python-sdk/releases).

## 1.10.0 (unreleased)

Requires a Dime Payments API that sends the processor outage codes to see the new exceptions; older
servers keep raising `ServerException`, and nothing changes unless you opt in to retries.

### Added

- `ProcessorUnreachableException`: HTTP 503 with code `processor_unreachable`. The payment processor
  could not be reached and nothing was sent, so it is safe to retry, with the same `Idempotency-Key`
  too. `get_retry_after()` gives the API's `Retry-After` in seconds.
- `ProcessorNoAnswerException`: HTTP 504 or 502 with code `processor_no_answer`. The request may
  have gone through; check the transaction before retrying.
- Both extend `ServerException` (and `ApiException`), so existing handlers still catch them.
- Every exception exposes `get_code()` and `is_retryable()`, read from the API's `data.code` and
  `data.retryable` (`None` / `False` when absent).
- `Config(max_processor_retries=0)`: opt-in automatic retry of `processor_unreachable` only. Each
  retry honours `Retry-After` (capped at 60 seconds) and resends the same `Idempotency-Key`; with it
  on, a POST or PATCH sent without a key gets a generated one (UUID) before the first attempt.

### Changed

- A 503 `processor_unreachable` or 502/504 `processor_no_answer` is no longer retried by
  `max_retries`. The 503 is retried only through `max_processor_retries`; the 502/504 is never
  retried automatically. Plain 5xx responses keep the existing `max_retries` behaviour.
