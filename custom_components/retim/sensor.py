"""RETIM sensors."""
from __future__ import annotations

from datetime import date

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory

from .const import CURRENCY, PAYMENTS_URL
from .entity import RetimEntity


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([
        AmountDue(c), NextDue(c), UnpaidCount(c), LatestInvoice(c), LastPayment(c), PaidThisYear(c),
        NextInvoice(c), PersonsBilled(c), Tariff(c), Account(c),
    ])


class AmountDue(RetimEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_icon = "mdi:cash-clock"

    def __init__(self, c):
        super().__init__(c, "amount_due")

    @property
    def native_value(self):
        return self.coordinator.data.total_to_pay

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        return {
            **self._base_attrs(),
            "overdue": d.overdue,
            "unpaid_invoices": [{**i.as_dict(), "pdf_url": self.coordinator.pdf_url(i)} for i in d.unpaid],
        }


class NextDue(RetimEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.DATE
    _attr_icon = "mdi:calendar-alert"

    def __init__(self, c):
        super().__init__(c, "next_due_date")

    @property
    def native_value(self):
        return self.coordinator.data.next_due

    @property
    def extra_state_attributes(self):
        nd = self.coordinator.data.next_due
        return {**self._base_attrs(), "days_left": (nd - date.today()).days if nd else None}


class UnpaidCount(RetimEntity, SensorEntity):
    _attr_icon = "mdi:file-document-alert-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, c):
        super().__init__(c, "unpaid_invoices")

    @property
    def native_value(self):
        return len(self.coordinator.data.unpaid)


class LatestInvoice(RetimEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY
    _attr_icon = "mdi:file-document-outline"

    def __init__(self, c):
        super().__init__(c, "latest_invoice")

    @property
    def native_value(self):
        inv = self.coordinator.data.latest
        return inv.amount if inv else None

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        inv = d.latest
        attrs = {**self._base_attrs(), **(inv.as_dict(lines=True) if inv else {})}
        attrs["pdf_url"] = self.coordinator.pdf_url(inv)
        attrs["invoices"] = [{**i.as_dict(), "pdf_url": self.coordinator.pdf_url(i)} for i in d.sorted_invoices]
        return attrs


class LastPayment(RetimEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY
    _attr_icon = "mdi:cash-check"

    def __init__(self, c):
        super().__init__(c, "last_payment")

    @property
    def native_value(self):
        p = self.coordinator.data.last_payment
        return p.amount if p else None

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        p = d.last_payment
        paid = next((i for i in d.invoices if p and i.number == p.invoice_number), None) or d.last_paid_invoice
        return {
            **(p.as_dict() if p else {}),
            "invoice": paid.number if paid else (p.invoice_number if p else None),
            "invoice_pdf_url": self.coordinator.pdf_url(paid),
            "payments_url": PAYMENTS_URL,
            "payments": [x.as_dict() for x in sorted(d.payments, key=lambda x: x.date or date.min, reverse=True)],
        }


class PaidThisYear(RetimEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_icon = "mdi:cash-multiple"

    def __init__(self, c):
        super().__init__(c, "paid_this_year")

    @property
    def native_value(self):
        return self.coordinator.data.paid_in_year(date.today().year)

    @property
    def extra_state_attributes(self):
        d, y = self.coordinator.data, date.today().year
        return {"year": y, "invoiced_this_year": d.invoiced_in_year(y), "paid_last_year": d.paid_in_year(y - 1),
                "invoiced_last_year": d.invoiced_in_year(y - 1)}


class NextInvoice(RetimEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.DATE
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, c):
        super().__init__(c, "next_invoice")

    @property
    def native_value(self):
        return self.coordinator.data.next_invoice_estimate

    @property
    def extra_state_attributes(self):
        return {"estimated": True}


class PersonsBilled(RetimEntity, SensorEntity):
    _attr_icon = "mdi:account-group"
    _attr_native_unit_of_measurement = "persons"

    def __init__(self, c):
        super().__init__(c, "persons_billed")

    @property
    def native_value(self):
        inv = self.coordinator.data.latest
        p = inv.persons if inv else None
        return int(p) if p is not None and float(p).is_integer() else p


class Tariff(RetimEntity, SensorEntity):
    _attr_icon = "mdi:tag-outline"
    _attr_native_unit_of_measurement = f"{CURRENCY}/person/month"
    _attr_suggested_display_precision = 2

    def __init__(self, c):
        super().__init__(c, "tariff")

    @property
    def native_value(self):
        inv = self.coordinator.data.latest
        return inv.monthly_price if inv else None

    @property
    def extra_state_attributes(self):
        inv = self.coordinator.data.latest
        price = inv.monthly_price if inv else None
        return {"vat_excluded": True, "with_vat_21": round(price * 1.21, 2) if price else None}


class Account(RetimEntity, SensorEntity):
    _attr_icon = "mdi:card-account-details-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, c):
        super().__init__(c, "account")

    @property
    def native_value(self):
        return (self.coordinator.data.customer or {}).get("custAccount")

    @property
    def extra_state_attributes(self):
        cust = self.coordinator.data.customer or {}
        addresses = [a.get("address") for a in cust.get("addresses") or [] if isinstance(a, dict)]
        return {
            "customer_name": cust.get("name"),
            "customer_type": cust.get("typeName"),
            "address": addresses[0] if addresses else None,
            "e_invoice_only": bool(cust.get("invoiceExclusiveOnEmail")),
            "sms_notifications": bool(cust.get("sendSms")),
            "pending_requests": cust.get("pendingRequests"),
        }
