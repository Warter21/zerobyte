"""Zerobyte server update entity (notification only, no install)."""
from __future__ import annotations

from homeassistant.components.update import UpdateEntity
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, GITHUB_RELEASE_URL


def _updates(coordinator) -> dict:
    return ((coordinator.data or {}).get("system") or {}).get("updates") or {}


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    added = False

    @callback
    def _maybe_add() -> None:
        nonlocal added
        if added or not _updates(coordinator):
            return
        added = True
        async_add_entities([ZerobyteUpdateEntity(coordinator, entry.entry_id)])

    _maybe_add()
    entry.async_on_unload(coordinator.async_add_listener(_maybe_add))


class ZerobyteUpdateEntity(CoordinatorEntity, UpdateEntity):
    """Shows whether a newer Zerobyte server release is available."""

    _attr_name = "Zerobyte Server"
    _attr_title = "Zerobyte"

    def __init__(self, coordinator, entry_id: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_server_update"

    @property
    def device_info(self):
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.config_entry.entry_id)},
            name="Zerobyte",
            manufacturer="Zerobyte",
        )

    @property
    def installed_version(self) -> str | None:
        return _updates(self.coordinator).get("currentVersion")

    @property
    def latest_version(self) -> str | None:
        data = _updates(self.coordinator)
        return data.get("latestVersion") or data.get("currentVersion")

    @property
    def release_url(self) -> str | None:
        latest = self.latest_version
        if not latest:
            return None
        tag = latest if str(latest).startswith("v") else f"v{latest}"
        return GITHUB_RELEASE_URL.format(tag=tag)

    @property
    def available(self) -> bool:
        return super().available and self.installed_version is not None
