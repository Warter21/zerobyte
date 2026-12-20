"""Zerobyte sensors (compact attribute-based version with icons)."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.device_registry import DeviceInfo
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    entities = []
    data = coordinator.data or {}

    # -----------------------------
    # SOURCES (formerly "volumes")
    # -----------------------------
    for vol in data.get("sources", []):
        entities.append(ZerobyteSourceSensor(coordinator, vol))

    # -----------------------------
    # REPOSITORIES
    # -----------------------------
    for repo in data.get("repositories", []):
        entities.append(ZerobyteRepositorySensor(coordinator, repo))

    # -----------------------------
    # BACKUPS
    # -----------------------------
    for backup in data.get("backups", []):
        entities.append(ZerobyteBackupSensor(coordinator, backup))

    async_add_entities(entities, True)

    known_ids: set[str] = {e.unique_id for e in entities}

    def _check_new_entities() -> None:
        data = coordinator.data or {}
        new_entities = []

        for vol in data.get("sources", []):
            uid = f"zerobyte_volume_{vol.get('name')}"
            if uid not in known_ids:
                known_ids.add(uid)
                new_entities.append(ZerobyteSourceSensor(coordinator, vol))

        for repo in data.get("repositories", []):
            uid = f"zerobyte_repository_{repo.get('id')}"
            if uid not in known_ids:
                known_ids.add(uid)
                new_entities.append(ZerobyteRepositorySensor(coordinator, repo))

        for backup in data.get("backups", []):
            uid = f"zerobyte_backup_{backup.get('id')}"
            if uid not in known_ids:
                known_ids.add(uid)
                new_entities.append(ZerobyteBackupSensor(coordinator, backup))

        if new_entities:
            async_add_entities(new_entities, True)

    entry.async_on_unload(
        coordinator.async_add_listener(_check_new_entities)
    )

# ============================================================
# BASE CLASS
# ============================================================

class ZerobyteBaseSensor(CoordinatorEntity, SensorEntity):
    """Base class for compact Zerobyte sensors."""

    def __init__(self, coordinator, item):
        super().__init__(coordinator)
        self._item = item

    @property
    def device_info(self):
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.config_entry.entry_id)},
            name="Zerobyte",
            manufacturer="Zerobyte",
        )

    def _find_item(self):
        data = self.coordinator.data or {}
        if self._entity_type == "source":
            for v in data.get("sources", []):
                if v.get("name") == self._item.get("name"):
                    return v
        elif self._entity_type == "repository":
            for r in data.get("repositories", []):
                if r.get("id") == self._item.get("id"):
                    return r
        elif self._entity_type == "backup":
            for b in data.get("backups", []):
                if b.get("id") == self._item.get("id"):
                    return b
        return self._item

# ============================================================
# SOURCE SENSOR (formerly "volume")
# ============================================================

class ZerobyteSourceSensor(ZerobyteBaseSensor):
    def __init__(self, coordinator, item):
        super().__init__(coordinator, item)
        self._entity_type = "source"
        
    @property
    def name(self):
        return f"Zerobyte Source – {self._item.get('name')}"

    @property
    def unique_id(self):
        # NOTE: kept as "zerobyte_volume_*" on purpose so existing entities
        # (and their history) survive the volume -> source rename.
        return f"zerobyte_volume_{self._item.get('name')}"

    @property
    def icon(self):
        status = (self._find_item().get("status") or "").lower()
        if status == "mounted":
            return "mdi:harddisk"
        if status == "error":
            return "mdi:harddisk-alert"
        return "mdi:harddisk-off"

    @property
    def state(self):
        item = self._find_item()
        return item.get("status")

    @property
    def extra_state_attributes(self):
        item = self._find_item()
        stat = item.get("statfs", {})

        return {
            "total": stat.get("total"),
            "used": stat.get("used"),
            "free": stat.get("free"),
            "path": item.get("config", {}).get("path"),
            "backend": item.get("config", {}).get("backend"),
        }


# ============================================================
# REPOSITORY SENSOR
# ============================================================

class ZerobyteRepositorySensor(ZerobyteBaseSensor):
    def __init__(self, coordinator, item):
        super().__init__(coordinator, item)
        self._entity_type = "repository"
        
    @property
    def name(self):
        return f"Zerobyte Repository – {self._item.get('name')}"

    @property
    def unique_id(self):
        return f"zerobyte_repository_{self._item.get('id')}"

    @property
    def icon(self):
        status = (self._find_item().get("status") or "").lower()
        if status == "healthy":
            return "mdi:folder-sync"
        if status == "error":
            return "mdi:folder-alert"
        return "mdi:folder-sync-outline"

    @property
    def state(self):
        item = self._find_item()
        return item.get("status")

    @property
    def extra_state_attributes(self):
        item = self._find_item()
        stats = item.get("stats") or {}
        snaps = item.get("snapshots", [])

        last_snap = None
        if snaps:
            ts = max(snaps, key=lambda s: s.get("time", 0)).get("time")
            if ts:
                if ts > 1e10:
                    ts = ts / 1000
                last_snap = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()

        total = stats.get("total_size")
        uncompressed = stats.get("total_uncompressed_size")
        ratio = stats.get("compression_ratio")
        saving = stats.get("compression_space_saving")

        # Fill gaps if the server only reports the raw sizes.
        if ratio is None and total and uncompressed:
            ratio = round(uncompressed / total, 2)
        if saving is None and total is not None and uncompressed:
            saving = round((1 - total / uncompressed) * 100, 1)

        return {
            "snapshots_count": len(snaps) or stats.get("snapshots_count"),
            "last_snapshot": last_snap,
            "compression_ratio": ratio,
            "compression_space_saving": saving,
            "compression_progress": stats.get("compression_progress"),
            "total_size": total,
            "uncompressed_size": uncompressed,
            "total_file_count": stats.get("total_file_count"),
        }


# ============================================================
# BACKUP SENSOR
# ============================================================

class ZerobyteBackupSensor(ZerobyteBaseSensor):
    def __init__(self, coordinator, item):
        super().__init__(coordinator, item)
        self._entity_type = "backup"
    
    @property
    def name(self):
        return f"Zerobyte Backup – {self._item.get('name')}"

    @property
    def unique_id(self):
        return f"zerobyte_backup_{self._item.get('id')}"

    @property
    def icon(self):
        status = (self._find_item().get("lastBackupStatus") or "").lower()
        if status == "success":
            return "mdi:check-circle"
        if status == "failed":
            return "mdi:alert-circle"
        if status == "running":
            return "mdi:progress-clock"
        return "mdi:backup-restore"

    @property
    def state(self):
        item = self._find_item()
        return item.get("lastBackupStatus")

    @property
    def extra_state_attributes(self):
        item = self._find_item()

        def fmt(ts):
            if not ts:
                return None
            if ts > 1e10:
                ts = ts / 1000
            return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()

        return {
            "last_backup": fmt(item.get("lastBackupAt")),
            "next_backup": fmt(item.get("nextBackupAt")),
            "source": (item.get("source") or item.get("volume") or {}).get("name"),
            "volume": (item.get("volume") or item.get("source") or {}).get("name"),  # deprecated alias
            "repository": item.get("repository", {}).get("name"),
            "cron": item.get("cronExpression"),
            "retention": item.get("retentionPolicy"),
        }
