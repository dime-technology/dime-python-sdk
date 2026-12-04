from dataclasses import dataclass
from typing import Any

from ..support.arr import arr_int, arr_string


@dataclass
class Designation:
    """
    A fund (item) or campaign a :class:`Transaction` is credited to. A deleted
    fund or campaign keeps its name.
    """

    id: int | None = None
    name: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'Designation':
        return cls(id=arr_int(data, 'id'), name=arr_string(data, 'name'))

    @classmethod
    def from_key(cls, data: dict[str, Any], key: str) -> 'Designation | None':
        """The designation under ``key``, or ``None`` when the API sent null or nothing."""
        value = data.get(key)
        return cls.from_dict(value) if isinstance(value, dict) else None


@dataclass
class DesignationPart:
    """
    One fund's share of a :class:`Transaction`: one entry per fund the gift went
    to. ``amount`` leaves out any processing fee the payer covered, so the parts
    add up to the gift. It is a decimal string, like every amount in this SDK.
    """

    item: Designation | None = None
    amount: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'DesignationPart':
        return cls(item=Designation.from_key(data, 'item'), amount=arr_string(data, 'amount'))
