from dataclasses import dataclass, field
from typing import Any

from ..support.arr import arr_string


@dataclass
class Customer:
    """
    A customer as returned by the customer endpoints (list, show, create, update).

    ``removed`` is ``True`` when the merchant has taken the customer off their
    list, with ``customers.delete()`` or on their own screen, and
    ``customers.restore()`` puts them back. It is ``None`` against an API that
    predates it.

    ``warnings`` is only filled on a create: each key is a field that was not
    saved (``phone``, ``address``) or an action that was not taken
    (``removed``: the customer is one the merchant removed, and creating them
    again did not put them back), and its value says why. Empty when everything
    was saved.

    ``external_id_one`` is the calling merchant's own ID for the customer, or
    ``None`` when they have not given one. Another merchant's ID for the same
    person is never returned.
    """

    uuid: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    email: str | None = None
    addr1: str | None = None
    addr2: str | None = None
    addr3: str | None = None
    city: str | None = None
    state: str | None = None
    zip: str | None = None
    country: str | None = None
    removed: bool | None = None
    warnings: dict[str, str] = field(default_factory=dict)
    external_id_one: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any], warnings: dict[str, Any] | None = None) -> 'Customer':
        """``warnings`` is the response's top-level ``warnings``, if any."""
        removed = data.get('removed')

        return cls(
            uuid=arr_string(data, 'uuid'),
            first_name=arr_string(data, 'first_name'),
            last_name=arr_string(data, 'last_name'),
            phone=arr_string(data, 'phone'),
            email=arr_string(data, 'email'),
            addr1=arr_string(data, 'addr1'),
            addr2=arr_string(data, 'addr2'),
            addr3=arr_string(data, 'addr3'),
            city=arr_string(data, 'city'),
            state=arr_string(data, 'state'),
            zip=arr_string(data, 'zip'),
            country=arr_string(data, 'country'),
            removed=None if removed is None else bool(removed),
            warnings={
                str(key): str(value)
                for key, value in (warnings or {}).items()
                if isinstance(value, (str, int, float, bool))
            },
            external_id_one=arr_string(data, 'external_id_one'),
        )
