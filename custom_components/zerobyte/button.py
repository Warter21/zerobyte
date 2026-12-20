"""Zerobyte buttons: run / stop / apply retention for backups, doctor for repositories."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import ZerobyteAuthError, ZerobyteConnectionError
from .const import DOMAIN


@dataclass(frozen=True)
class _Action:
    key: str
    label: str
    icon: str
    method: str  # name of the ZerobyteClient coroutine to call


BACKUP_ACTIONS = (
    _Action("run", "Run now", "mdi:play-circle", "run_backup"),
    _Action("stop", "Stop", "mdi:stop-circle", "stop_backup"),
    _Action("forget", "Apply retention", "mdi:broom", "forget_backup"),
)
REPOSITORY_ACTIONS = (
    _Action("doctor", "Run doctor", "mdi:stethoscope", "run_repository_doctor"),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        data = coordinator.data or {}
        new: list[ZerobyteButton] = []

        for b in data.get("backups", []):
            for action in BACKUP_ACTIONS:
                uid = f"zerobyte_backup_{b.get('id')}_{action.key}"
                if uid not in known:
                    known.add(uid)
                    new.append(ZerobyteButton(coordinator, "backup", b, action, uid))

        for r in data.get("repositories", []):
            for action in REPOSITORY_ACTIONS:
                uid = f"zerobyte_repository_{r.get('id')}_{action.key}"
                if uid not in known:
                    known.add(uid)
                    new.append(ZerobyteButton(coordinator, "repository", r, action, uid))

        if new:
            async_add_entities(new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class ZerobyteButton(CoordinatorEntity, ButtonEntity):
    """One action button for a backup schedule or repository."""

    def __init__(self, coordinator, kind: str, item: dict, action: _Action, uid: str) -> None:
        super().__init__(coordinator)
        self._kind = kind  # "backup" | "repository"
        self._item = item
        self._action = action
        self._attr_unique_id = uid
        self._attr_icon = action.icon
        label = "Backup" if kind == "backup" else "Repository"
        self._attr_name = f"Zerobyte {label} – {item.get('name')}: {action.label}"

    @property
    def device_info(self):
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.config_entry.entry_id)},
            name="Zerobyte",
            manufacturer="Zerobyte",
        )

    def _ref(self) -> str:
        # The REST API addresses objects by shortId; fall back to id.
        key = "backups" if self._kind == "backup" else "repositories"
        for it in (self.coordinator.data or {}).get(key, []):
            if it.get("id") == self._item.get("id"):
                return it.get("shortId") or it.get("id")
        return self._item.get("shortId") or self._item.get("id")

    async def async_press(self) -> None:
        method = getattr(self.coordinator.client, self._action.method)
        try:
            await method(self._ref())
        except ZerobyteAuthError as err:
            self.coordinator.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(f"Zerobyte authentication failed: {err}") from err
        except ZerobyteConnectionError as err:
            raise HomeAssistantError(
                f"Zerobyte action '{self._action.label}' failed: {err}"
            ) from err
        await self.coordinator.async_request_refresh()
