"""Shared base entity."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, PAY_URL, PORTAL_URL
from .coordinator import RetimCoordinator


class RetimEntity(CoordinatorEntity[RetimCoordinator]):
    _attr_has_entity_name = True
    # signed links change weekly and invoice detail is bulky: keep them out of the recorder
    _unrecorded_attributes = frozenset({"pdf_url", "lines", "invoices", "payments", "unpaid_invoices"})

    def __init__(self, coordinator: RetimCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name="RETIM",
            manufacturer="RETIM Ecologic Service",
            model="Contul meu",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=PORTAL_URL,
        )

    def _base_attrs(self) -> dict:
        cust = self.coordinator.data.customer or {}
        attrs = {"pay_url": PAY_URL}
        if cust.get("custAccount"):
            attrs["account"] = cust["custAccount"]
        if cust.get("name"):
            attrs["customer_name"] = cust["name"]
        return attrs
