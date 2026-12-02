"""RETIM: is anything waiting to be paid / overdue?"""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .entity import RetimEntity


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([PaymentDue(c), Overdue(c)])


class PaymentDue(RetimEntity, BinarySensorEntity):
    _attr_icon = "mdi:cash-alert"

    def __init__(self, c):
        super().__init__(c, "payment_due")

    @property
    def is_on(self):
        return self.coordinator.data.total_to_pay > 0

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        nd = d.next_due
        first = min(d.unpaid, key=lambda i: i.due or nd) if d.unpaid else None
        return {**self._base_attrs(), "amount": d.total_to_pay,
                "due_date": nd.isoformat() if nd else None,
                "overdue": d.overdue,
                "invoice": first.number if first else None,
                "pdf_url": self.coordinator.pdf_url(first),
                "online_payment_available": not d.payments_disabled,
                "portal_notice": d.banner}


class Overdue(RetimEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_icon = "mdi:alert-circle-outline"

    def __init__(self, c):
        super().__init__(c, "overdue")

    @property
    def is_on(self):
        return self.coordinator.data.overdue
