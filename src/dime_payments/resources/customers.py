from __future__ import annotations

from typing import Any

from ..data_objects.customer import Customer
from ..data_objects.customer_removal_result import CustomerRemovalResult
from ..data_objects.message_result import MessageResult
from ..pagination.cursor_page import CursorPage
from .abstract_resource import AbstractResource


class Customers(AbstractResource):
    def list(self, sid: str, filters: dict[str, Any] | None = None) -> CursorPage[Customer]:
        """
        List a merchant's customers. Removed customers are included, marked
        ``removed``; pass ``{'removed': True}`` for only those, or
        ``{'removed': False}`` for only the ones still on the list.
        """
        body = self._envelope({'sid': sid}, filters or {})
        return self._paginate('GET', 'customer/list', body, Customer.from_dict)

    def show(self, sid: str, filters: dict[str, Any]) -> Customer:
        raw = self._transport.request('GET', 'customer/show', self._envelope({'sid': sid}, filters))
        return Customer.from_dict(raw.get('data') or {})

    def create(self, sid: str, attributes: dict[str, Any]) -> Customer:
        """
        Create a customer. Anything not saved comes back in the customer's
        ``warnings``, including ``removed`` when the customer is one the
        merchant took off their list: their details are saved, but they stay
        removed until :meth:`restore`.
        """
        body = self._envelope({'sid': sid} | attributes)
        raw = self._transport.request('POST', 'customer/create', body)
        warnings = raw.get('warnings')
        return Customer.from_dict(raw.get('data') or {}, warnings if isinstance(warnings, dict) else None)

    def update(self, sid: str, filters: dict[str, Any], attributes: dict[str, Any]) -> Customer:
        body = self._envelope({'sid': sid} | attributes, filters)
        raw = self._transport.request('PATCH', 'customer/update', body)
        return Customer.from_dict(raw.get('data') or {})

    def delete(self, sid: str, filters: dict[str, Any]) -> CustomerRemovalResult:
        """
        Remove a customer from the merchant's list. The record stays, along
        with the merchant's addresses for them, so :meth:`restore` can put them
        back. Their recurring payments, subscriptions and recurring invoice
        schedules with the merchant are cancelled, and the result counts them.
        """
        raw = self._transport.request('POST', 'customer/delete', self._envelope({'sid': sid}, filters))
        return CustomerRemovalResult.from_dict(raw.get('data') or raw)

    def restore(self, sid: str, filters: dict[str, Any]) -> MessageResult:
        """
        Put a removed customer back on the merchant's list. Nothing cancelled
        when they were removed is restarted. For a customer already on the list
        it succeeds and changes nothing; the message says which happened. Needs
        the ``customer:create`` ability.
        """
        raw = self._transport.request('POST', 'customer/restore', self._envelope({'sid': sid}, filters))
        return MessageResult.from_dict(raw.get('data') or raw)
