# Dime Payments Python SDK

A typed Python client for the [Dime Payments](https://dimepayments.com) API.
Works with Python 3.10+ on any platform.

```python
from dime_payments import Client

dime = Client('your-api-token')

txn = dime.transactions.charge_card('000010', {
    'amount': '49.99',
    'token': 'tok_abc123',
})

print(txn.transaction_status)  # "Success"
```

## Requirements

- Python 3.10+
- A Dime API token (a Laravel Sanctum personal access token). Tokens are minted inside the
  Dime application, not via this SDK, and carry abilities (e.g. `transaction:charge-card-token`,
  `customer:read`) that gate which calls succeed.

## Installation

```bash
pip install dime-python-sdk
```

## Configuration

The simplest setup needs only a token:

```python
dime = Client('your-api-token')
```

Point it at another environment, or use `Config` for full control:

```python
from dime_payments import Client, Config

# Staging environment
dime = Client('your-api-token', 'https://staging.dimepayments.com')

# Full control
dime = Client(Config(
    token='your-api-token',
    base_url='https://app.dimepayments.com',
    timeout=30.0,       # seconds
    max_retries=2,      # retries 429 / 5xx / network errors with backoff
    retry_base_delay=0.5,
    max_processor_retries=0,  # opt in to retrying a payment processor outage (see below)
))
```

The SDK sends `Authorization: Bearer <token>` and JSON headers on every request. Transient
failures (HTTP 429 and 5xx, network errors) are retried with exponential backoff, honoring the
`Retry-After` header when present. Charges, authorizations, captures, refunds and voids carry an
`Idempotency-Key`, so a retry of one the API already processed cannot move money twice (see
[Idempotency keys](#idempotency-keys)). A payment processor outage is handled on its own terms; see
[Processor outages and retries](#processor-outages-and-retries).

## Resources

Every resource hangs off the client as a property. The merchant `sid` is always passed
explicitly; remaining fields go in an `attributes` or `filters` dict. All amounts are
returned as strings to avoid float rounding.

| Property                        | Endpoints                                                             |
| ------------------------------- | --------------------------------------------------------------------- |
| `dime.transactions`             | charge_card, charge_card_token, charge_ach, authorize, capture, tokenize_card, refund, void, show, list |
| `dime.customers`                | list, show, create, update, delete (remove from list), restore        |
| `dime.payment_methods`          | list, show, create, update, delete                                    |
| `dime.merchants`                | list, show, create, update, get_form_link, application_status         |
| `dime.addresses`                | list, show, create, update, delete                                    |
| `dime.deposits`                 | list, list_with_transactions, show                                    |
| `dime.recurring_payments`       | list, show, create, edit, pause, cancel, activate, delete             |
| `dime.invoices`                 | list, show, create, update, delete, send, mark_sent, void, duplicate, pay, get_link, list_items, add_line_item, update_line_item, delete_line_item, create_item |
| `dime.recurring_invoices`       | list, show, create, cancel                                            |
| `dime.chargebacks`              | list, show                                                            |
| `dime.documents`                | upload, list                                                          |
| `dime.funds`                    | balance, transactions, release                                        |
| `dime.subscription_plans`       | list, show, create, edit, delete, publish, archive, unarchive, subscribe |
| `dime.subscriptions`            | list, show, pause, resume, cancel                                     |

### Transactions

```python
# Charge a stored token
txn = dime.transactions.charge_card('000010', {
    'amount': '100.00',
    'token': 'tok_abc123',
    'email': 'customer@example.com',
})

# Charge raw card details (merchant must be PCI compliant)
txn = dime.transactions.charge_card('000010', {
    'amount': '100.00',
    'cardholder_name': 'John Doe',
    'card_number': '4111111111111111',
    'expiration_date': '01/2027',
    'cvv': '123',
})

# ACH
txn = dime.transactions.charge_ach('000010', {
    'routing_number': '123456789',
    'account_number': '9876543210',
    'account_type': 'Checking',
    'account_name': 'John Doe',
    'amount': '75.00',
})

# Tokenize without charging
result = dime.transactions.tokenize_card('000010', {
    'cardholder_name': 'John Doe',
    'card_number': '4111111111111111',
    'expiration_date': '01/2027',
})
print(result.token)

# Refund / void
dime.transactions.refund('000010', {'amount': '25.00', 'transaction_info_id': 123456})
dime.transactions.void('000010', 'CC', 123456)

# Read
txn = dime.transactions.show('000010', {'transaction_info_id': 123456})
```

#### Where a gift went, and what it cost

```python
txn.items                        # one DesignationPart per fund: .item (id, name), .amount
txn.item.name if txn.item else None   # the fund, when the gift went to exactly one
txn.campaign                     # the campaign it came through, or None
txn.parent_transaction_number    # on a refund or return, the gift it reverses

# None until the nightly settlement prices the transaction:
txn.discount_fee
txn.per_trans_fee
txn.net_amount                   # what reached the merchant
txn.gross_amount                 # the same as amount
txn.cover_processing_amount      # the part of gross the payer added to cover the fee
```

Refunds, returns, their fees and chargebacks name no fund or campaign: read them through the gift.
Each part's `amount` leaves out any fee the payer covered, so the parts add up to the gift.

#### Authorize now, capture later

`authorize()` holds the amount on the card without moving money. Pass its `transaction_number` to
`capture()` to collect, or to `void()` to release the hold. Capture promptly — the issuer drops an
uncaptured hold on its own schedule — and only once: a partial capture settles that amount and
releases the rest. Needs the `transaction:authorize-capture` ability.

```python
auth = dime.transactions.authorize('000010', {'amount': '100.00', 'token': 'tok_abc123'})

# Collect it: omit the amount to capture the full hold
dime.transactions.capture('000010', auth.transaction_number, '80.00')

# ...or release the hold instead
dime.transactions.void('000010', 'CC', auth.transaction_number)
```

`capture()` returns a `CaptureResult` (v1.6.0+) that says what was taken. It is a `MessageResult`,
so `message` still works. Amounts are two-decimal strings.

```python
from dime_payments import CaptureException

try:
    capture = dime.transactions.capture('000010', auth.transaction_number, '80.00')
    capture.authorized_amount  # "100.00"
    capture.captured_amount    # "80.00"
    capture.status             # "captured"
    capture.captured_at        # "2026-10-13T15:02:11-04:00"
except CaptureException as e:
    e.error_code  # "already_captured", "voided", "processor_declined", ...
    e.reason      # on processor_declined only: why it was refused
```

A refused capture raises `CaptureException`. Several refusals share one message, so branch on
`error_code`:

| `error_code`                   | Meaning                                                            |
| ------------------------------ | ------------------------------------------------------------------ |
| `not_found`                    | No transaction with that number for this merchant                  |
| `already_captured`             | The money was already taken, by an earlier capture or a sale       |
| `voided`                       | The authorization was voided                                       |
| `refunded`                     | The transaction was refunded                                       |
| `authorization_declined`       | The authorization itself was declined, so nothing was held         |
| `not_an_authorization`         | Not an open card authorization (an ACH payment, for example)       |
| `amount_exceeds_authorization` | The amount is more than the hold                                   |
| `processor_declined`           | Refused when sent; `reason` says why. An expired hold ends up here |

A code the SDK doesn't list yet is passed through as given. `CaptureException` is both an
`ApiException` and a `ValidationException`, which is what a refused capture raised before 1.6.0, so
existing handlers still catch it. Field validation errors still raise a plain `ValidationException`.

#### Idempotency keys

`charge_card`, `charge_card_token`, `charge_ach`, `authorize`, `capture`, `refund` and `void` send
an `Idempotency-Key` header. Without one, a charge that timed out after the API processed it would
be charged again by the SDK's automatic retry; with one, the API returns the original response
instead of calling the processor a second time.

If you pass nothing, the SDK generates a new key (a UUID) for each call and reuses it for that
call's automatic retries. To make your own retries safe too — after a crash, or a
`ConnectionException` once the SDK's retries run out — pass a key tied to the payment and send the
same one again:

```python
txn = dime.transactions.charge_card('000010', {
    'amount': '100.00',
    'token': 'tok_abc123',
}, idempotency_key='order-1001-charge')

dime.transactions.refund('000010', {'amount': '25.00', 'transaction_info_id': 123456},
                         idempotency_key='order-1001-refund-1')
```

Keys are 1–255 printable ASCII characters, scoped to your API account, and kept for 7 days. Use a
new key for each new payment. A refused key raises `IdempotencyException`: HTTP 422 when the key was
already used for a different request, HTTP 409 when a request with the key is still in progress or
did not finish (try again shortly; if it persists, check the transaction list before retrying with
a new key).

### Merchant onboarding

Follow up an application sent with `get_form_link()`. `status` is the headline; while it is
`underwriting`, read `application_status` — only `needs_documents` asks you to act. `boarded` says
whether the merchant can take money. The `application_status_changed` webhook carries the same
fields, so poll only to reconcile.

```python
status = dime.merchants.application_status('000010')
print(status.status, status.application_status, status.boarded)
```

### Customers, payment methods, addresses

```python
customer = dime.customers.create('000010', {
    'first_name': 'Jane',
    'last_name': 'Doe',
    'email': 'jane@example.com',
    'external_id_one': 'CRM-4417',  # your own ID for her, optional
})
customer.external_id_one  # 'CRM-4417'

# Change your ID for a customer, or pass None to clear it.
dime.customers.update('000010', {'uuid': customer.uuid}, {'external_id_one': 'CRM-5001'})

pm = dime.payment_methods.create('000010', {
    'uuid': customer.uuid,
    'type': 'cc',
    'cc_name_on_card': 'Jane Doe',
    'cc_number': '4111111111111111',
    'cc_expiration_date': '01/2027',
    'cc_brand': 'Visa',
    'default': True,
})

address = dime.addresses.create('000010', customer.uuid, {
    'recipient': 'Jane Doe',
    'line_one': '123 Main St',
    'city': 'Atlanta',
    'state': 'GA',
    'zip': '30301',
})
```

#### Removing and restoring a customer

`delete` takes a customer off the merchant's list. The record stays, along with the merchant's
addresses for them, so `restore` can put them back. Removing a customer cancels their recurring
payments, subscriptions and recurring invoice schedules with the merchant, and a restore does not
restart them.

```python
result = dime.customers.delete('000010', {'uuid': customer.uuid})
result.was_on_your_list                # False if they had already been removed
result.cancelled.recurring_payments    # how many the removal cancelled (cancelled is None on an older API)

dime.customers.restore('000010', {'uuid': customer.uuid})  # needs customer:create

customer.removed   # True while they are off the list; None against an older API

# Only removed customers, or only the ones still on the list. Leave it out for both.
page = dime.customers.list('000010', {'removed': True})
```

Creating a customer the merchant removed saves their details but does not put them back. The
returned customer says so in `customer.warnings['removed']`; call `restore` to add them back.

### Recurring payments

```python
rp = dime.recurring_payments.create('000010', {
    'name': 'Monthly donation',
    'amount': '25.00',
    'start_date': '2026-07-01 00:00:00',
    'recurrence_schedule': 'Monthly',
    'payment_method': pm.id,
    'customer_uuid': customer.uuid,
    'customer_covers_fee': True,  # optional: amount is what you net, the fee is added on top
    'item_id': item.id,           # optional: the designation; omit for the default item
})

rp.item.name if rp.item else None  # rp.item is None when the payment is unpinned
rp.cover_processing_amount          # the fee portion of amount, or None

# Unpin: each run is then credited to the merchant's default item at the time.
dime.recurring_payments.edit('000010', rp.id, {'item_id': None})

dime.recurring_payments.pause('000010', rp.id, '2026-09-01 00:00:00')
dime.recurring_payments.activate('000010', rp.id)
dime.recurring_payments.cancel('000010', rp.id)
```

### Invoices

Invoices are scoped to a merchant `sid` and built from line items that each reference a merchant
item (a fund or designation). Draft invoices can be edited; once sent they are locked.

Identify the customer with `customer_uuid` — the same uuid every other resource uses, and the only
identifier the customer endpoints return. `customer_id` is still accepted for older integrations.

**Statuses.** `invoice.status` is one of `draft`, `sent`, `viewed`, `partially_paid`, `paid`, `void` or
`refunded`. `paid` is not always final: if the customer's bank returns an ACH payment, the invoice is
reopened (back to `partially_paid`, `viewed` or `sent`, with `amount_paid` and `balance` updated) and an
`invoice_payment_returned` webhook fires. Re-read the invoice rather than caching a `paid` status forever.

```python
# Look up (or create) the merchant items a line can reference
items = dime.invoices.list_items('000010')
item = dime.invoices.create_item('000010', {
    'name': 'Consulting',
    'description': 'Professional services',
    'price': 125,
    'tax_deductible': False,
})

# Create a draft invoice with one or more line items
invoice = dime.invoices.create('000010', {
    'customer_uuid': customer.uuid,
    'customer_name': 'Jane Doe',
    'customer_email': 'jane@example.com',
    'payment_terms': 'net_15',  # due_on_receipt | net_15 | net_30 | net_60
    'lines': [
        {'item_id': item.id, 'name': 'Consulting', 'description': '2 hours',
         'quantity': 2, 'unit_price': 125},
    ],
})

# Line-item edits return the refreshed invoice, with totals recalculated
invoice = dime.invoices.add_line_item('000010', invoice.id, {
    'item_id': item.id, 'name': 'Setup', 'quantity': 1, 'unit_price': 50,
})
invoice = dime.invoices.update_line_item('000010', invoice.id, invoice.items[0].id, {'quantity': 3})
invoice = dime.invoices.delete_line_item('000010', invoice.id, invoice.items[0].id)

# Email it to the customer, or activate the pay link without emailing
dime.invoices.send('000010', invoice.id)
dime.invoices.mark_sent('000010', invoice.id)

# Share the public pay link
link = dime.invoices.get_link('000010', invoice.id)
print(link.public_url)

# Take a merchant-initiated payment. payment_type is required; omit amount to
# pay the full balance.
dime.invoices.pay('000010', invoice.id, {
    'payment_type': 'cc',  # cc | ach
    'token': pm.token,
    'amount': 125,
})

dime.invoices.void('000010', invoice.id)
dime.invoices.duplicate('000010', invoice.id)
```

#### Making the customer cover processing fees

Set `cover_fee_required` and the customer must pay the processing fee — it is not an optional
checkbox at checkout. The fee is **not** a line item and is **not** part of `total`: the merchant is
still owed `total`, and the fee is added on top of whatever the customer pays.

Card and ACH rates differ, so the charge depends on how the customer pays. `cover_fee_quote` gives
you both, quoted against the outstanding balance:

```python
invoice = dime.invoices.create('000010', {
    'customer_uuid': customer.uuid,
    'customer_name': 'Jane Doe',
    'customer_email': 'jane@example.com',
    'payment_terms': 'net_15',
    'cover_fee_required': True,  # omit to inherit the merchant's invoice setting
    'lines': [
        {'item_id': item.id, 'name': 'Consulting', 'quantity': 1, 'unit_price': 100},
    ],
})

invoice.total                      # '100.00' — what the merchant is owed
invoice.cover_fee_quote.cc_total   # '104.32' — charged if they pay by card
invoice.cover_fee_quote.ach_total  # '101.26' — charged if they pay by bank
```

The card figure is the higher of the two and is what the invoice and its emails lead with. A partial
payment re-quotes the fee against the partial amount, so treat the quote as "settling in full today"
rather than a fixed charge. `cover_fee_quote` is `None` when no fee is required.

To reconcile a payment, `amount` was credited to the invoice and `cover_fee` was charged on top:

```python
payment = invoice.payments[0]
payment.amount     # '100.00' — applied to the balance
payment.cover_fee  # '4.32'   — the fee the customer also paid
# The customer was charged amount + cover_fee.
```

`pay()` behaves the same way: the fee for the `payment_type` you pass is added to `amount`, so the
card or bank account is debited more than the invoice is credited.

### Recurring invoices

Templates that emit an invoice on a schedule. `cover_fee_required` is copied onto every invoice a
template generates.

```python
ri = dime.recurring_invoices.create('000010', {
    'customer_uuid': customer.uuid,
    'payment_terms': 'net_30',
    'recurring_frequency': 'Monthly',  # Weekly | Biweekly | FirstFifteenth | Monthly | Yearly
    'recurring_start_date': '2026-09-01',
    'cover_fee_required': True,  # optional
    'lines': [
        {'item_id': item.id, 'name': 'Retainer', 'quantity': 1, 'unit_price': 500},
    ],
})

print(ri.next_run_date, ri.upcoming_run_dates)

dime.recurring_invoices.cancel('000010', ri.id)
```

### Chargebacks and documents

Chargebacks arrive from the processor once a day; the chargeback webhooks tell you when one opens or
changes, and these endpoints let you reconcile. Contest one by uploading evidence as a
`RetrievalRequest` document against its `transaction_info_id`.

```python
for cb in dime.chargebacks.list('000010', {'representment_status': 'New'}).auto_paging():
    print(cb.transaction_info_id, cb.chargeback_amount, cb.representment_date)

cb = dime.chargebacks.show('000010', '8675309')

# Each file is a path or a (filename, bytes-or-file-object) pair. Up to 10 per call,
# 9 MB each, as PDF, JPG, PNG, DOC, DOCX or RTF.
result = dime.documents.upload(
    '000010',
    'RetrievalRequest',  # Verification | FraudHolds | Underwriting | RetrievalRequest
    ['receipt.pdf', ('signature.png', png_bytes)],
    chargeback_transaction_info_id=cb.transaction_info_id,
)
for failure in result.failed:  # files are stored independently; re-send only these
    print(failure.file_name, failure.reason)

docs = dime.documents.list('000010', {'chargeback_transaction_info_id': cb.transaction_info_id})
```

`upload()` is the one `multipart/form-data` request in the API; the SDK builds it for you. Uploading
does not forward anything to the processor — Dime reviews the documents and sends them on.

### Held funds

For merchants on a tier that holds their balance rather than sweeping it to the bank. Any other
merchant gets a `ValidationException` (422). Reading needs `funds:read`; releasing needs
`funds:release` on an affiliate key.

```python
balance = dime.funds.balance('000010')
print(balance.available, balance.releasable)  # release against releasable

# Release by amount...
result = dime.funds.release('000010', 'payout-2026-10-06-0001', amount='1500.00')

# ...or by payment, all or nothing
payable = dime.funds.transactions('000010')
result = dime.funds.release(
    '000010',
    'payout-2026-10-06-0002',
    transaction_info_ids=[t.transaction_info_id for t in payable.transactions],
)

print(result.release.status)  # released | failed | unknown, and later perhaps returned
```

Use a fresh `idempotency_key` for every intended release and reuse it when retrying: a repeat
returns the original release (`result.replayed`) instead of sending money twice. `unknown` means no
confirmation came back and it may have gone through; its amount stays out of `releasable` until it
is reconciled, so a later release cannot pay it twice. A release the processor declines is returned
with status `failed` and a `failure_reason`; nothing moved. A request refused before anything was
recorded raises: `ValidationException` (422) for more than is releasable or an ineligible payment,
`ApiException` (409) for a reused key or a release already in flight, and `ServerException` (503)
when the processor cannot be reached.

A release can also become `returned`, days after it was `released`, when the merchant's own bank
rejects the transfer and the money comes back. The API reports it on the `funds_release_failed`
webhook and when you retry with that release's key. `returned_at` says when, `return_code` gives the bank's reason
(`R02` account closed, `R03` no account, `R04` invalid account number), and `return_fee` what the return
cost. `fee` stays what the transfer was quoted at. `return_fee` can be empty until the return fee
has been reported.

### Subscription plans and subscriptions

A plan is a recurring offering built from merchant items. Create it as a draft, publish it, then
subscribe customers to it; each subscriber keeps their own snapshot, so later edits do not change
what they pay.

```python
plan = dime.subscription_plans.create('000010', {
    'name': 'Monthly Membership',
    'recurrence_schedule': 'Monthly',  # Weekly | Biweekly | FirstFifteenth | Monthly | Yearly
    'lines': [
        {'item_id': item.id, 'name': 'Base membership', 'quantity': 1, 'unit_price': 25},
    ],
})
dime.subscription_plans.publish('000010', plan.id)

# Charges the first payment now; a decline raises ValidationException
result = dime.subscription_plans.subscribe('000010', plan.id, customer.uuid, pm.id)

sub = dime.subscriptions.show('000010', result.subscription_id)
dime.subscriptions.pause('000010', sub.id, '2026-12-01')  # omit the date to pause indefinitely
dime.subscriptions.resume('000010', sub.id)
dime.subscriptions.cancel('000010', sub.id)

# edit() replaces the plan wholesale, so send every field and line
dime.subscription_plans.edit('000010', plan.id, {
    'name': 'Monthly Membership',
    'recurrence_schedule': 'Monthly',
    'lines': [{'item_id': item.id, 'name': 'Base membership', 'quantity': 1, 'unit_price': 30}],
})
dime.subscription_plans.archive('000010', plan.id)  # stop new sign-ups; unarchive() to reopen as a draft
```

## Pagination

List endpoints return a `CursorPage`. Iterate one page, walk pages manually, or stream every
item across all pages with `auto_paging()`:

```python
page = dime.transactions.list('000010', {
    'start_date': '2026-01-01 00:00:00',
    'end_date': '2026-01-31 23:59:59',
})

# First page only
for txn in page:
    print(txn.amount)

# Next page manually
if page.has_more():
    next_page = page.next()

# Every transaction across every page (fetches lazily)
for txn in page.auto_paging():
    print(txn.transaction_number)
```

## Error handling

Every failure raises a `DimeException` subclass. Catch the base type, or a specific one:

```python
from dime_payments import (
    DimeException,
    ValidationException,
    RateLimitException,
)
import time

try:
    dime.transactions.charge_card('000010', {'amount': '0'})
except ValidationException as e:
    e.get_errors()   # {'data.amount': ['must be greater than 0']}
    e.first_error()
except RateLimitException as e:
    wait = e.get_retry_after() or 1
    time.sleep(wait)
except DimeException as e:
    e.get_status_code()    # HTTP status
    e.get_response_body()  # decoded API body
```

| Exception                    | When                                                         |
| ---------------------------- | ------------------------------------------------------------ |
| `ValidationException`        | HTTP 400/422 with field errors                               |
| `AuthenticationException`    | HTTP 401 (missing/invalid token)                             |
| `PermissionDeniedException`  | HTTP 403 (belongs-to-company guard)                          |
| `NotFoundException`          | HTTP 404                                                     |
| `RateLimitException`         | HTTP 429 (carries `Retry-After`)                             |
| `ServerException`            | HTTP 5xx                                                     |
| `ProcessorUnreachableException` | HTTP 503 `processor_unreachable`: nothing sent, safe to retry |
| `ProcessorNoAnswerException` | HTTP 502/504 `processor_no_answer`: it may have gone through |
| `IdempotencyException`       | HTTP 409/422 refusing an `Idempotency-Key`                   |
| `CaptureException`           | A refused capture; `error_code` says why                     |
| `ConnectionException`        | No HTTP response (DNS, timeout, network error)               |
| `ApiException`               | Any other non-2xx                                            |

Every exception also carries `get_error_code()` and `is_retryable()`, read from the API's `data.code` and
`data.retryable`; they are `None` and `False` when the API sends neither, as older servers don't.

The exception message is the API's own where it sends one. The chargeback, document and
subscription lists return an empty page when nothing matches rather than raising; the older
endpoints still answer `404` in that case — `transactions`, `deposits`, `recurring_payments` and
`addresses`.

## Processor outages and retries

When the payment processor is down, a charge, refund or void answers in one of two ways, and they
need opposite handling:

| Exception                       | HTTP      | `get_error_code()`      | What happened                                   |
| ------------------------------- | --------- | ----------------------- | ----------------------------------------------- |
| `ProcessorUnreachableException` | 503       | `processor_unreachable` | The processor could not be reached. Nothing was sent, so nothing was charged. Safe to retry, with the same `Idempotency-Key` too. `get_retry_after()` gives the wait in seconds. |
| `ProcessorNoAnswerException`    | 504 / 502 | `processor_no_answer`   | The request reached the processor but no answer came back. It **may have gone through**: check the transaction before retrying. A retry with the same `Idempotency-Key` returns this same answer; a new key can charge twice. |

Both are `ServerException`s (and `ApiException`s), so existing handlers still catch them. Servers
older than these codes send a plain 5xx, which stays a `ServerException`.

The SDK can retry the 503 for you. It is off by default; turn it on with `max_processor_retries`:

```python
dime = Client(Config(token='your-api-token', max_processor_retries=2))
```

Each retry waits the API's `Retry-After` (or, without one, the usual exponential backoff from
`retry_base_delay`), at most 60 seconds, and resends the same
`Idempotency-Key`. With it on, a POST or PATCH you send without a key gets a generated one before the
first attempt, so a retry can never charge twice. Once the retries run out, the
`ProcessorUnreachableException` is raised. The 504/502 is **never** retried automatically, whatever
`max_retries` or `max_processor_retries` say:

```python
from dime_payments import ProcessorNoAnswerException, ProcessorUnreachableException

try:
    txn = dime.transactions.charge_ach('000010', {...}, idempotency_key='order-1001-ach')
except ProcessorUnreachableException as e:
    # Nothing was sent: queue it to try again after e.get_retry_after() seconds.
    ...
except ProcessorNoAnswerException:
    # It may have gone through: look it up before charging again.
    ...
```

`max_retries` keeps covering 429s, other 5xx and network errors as before.

## Notes

- **GET requests carry a JSON body.** The Dime API expects read parameters in the request body
  even for `GET` endpoints; the SDK handles this transparently. Point `base_url` at an `https://`
  origin — an `http://` URL that 301-redirects to `https` will have its request body dropped by the
  redirect, which surfaces as a `403` "You do not have access to this company." from the API.
- **No API versioning.** Endpoints live under `/api` with no version prefix.

## Development

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest                  # run tests
```

## License

MIT. See [LICENSE](LICENSE).
