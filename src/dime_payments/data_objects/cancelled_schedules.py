from dataclasses import dataclass
from typing import Any

from ..support.arr import arr_int


@dataclass
class CancelledSchedules:
    """
    What removing a customer cancelled: how many of their recurring payments,
    subscriptions and recurring invoice schedules with the merchant were ended.

    Nothing here is restarted by ``customers.restore()``.
    """

    recurring_payments: int | None = None
    subscriptions: int | None = None
    recurring_invoices: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'CancelledSchedules':
        return cls(
            recurring_payments=arr_int(data, 'recurring_payments'),
            subscriptions=arr_int(data, 'subscriptions'),
            recurring_invoices=arr_int(data, 'recurring_invoices'),
        )
