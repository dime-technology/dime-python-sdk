from dataclasses import dataclass
from typing import Any

from ..support.arr import arr_object_from, arr_string
from .cancelled_schedules import CancelledSchedules
from .message_result import MessageResult


@dataclass
class CustomerRemovalResult(MessageResult):
    """
    The response to removing a customer from a merchant's list.

    ``was_on_your_list`` is ``False`` when the customer had already been
    removed, so the call changed nothing. ``cancelled`` counts the schedules the
    removal ended.

    It is a :class:`MessageResult`, so ``message`` still reads as before. The
    extra fields are ``None`` against an API that predates them.
    """

    was_on_your_list: bool | None = None
    cancelled: CancelledSchedules | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'CustomerRemovalResult':
        was_on_your_list = data.get('was_on_your_list')
        cancelled = arr_object_from(data, ['cancelled'])

        return cls(
            message=arr_string(data, 'message'),
            was_on_your_list=None if was_on_your_list is None else bool(was_on_your_list),
            cancelled=CancelledSchedules.from_dict(cancelled) if cancelled else None,
        )
