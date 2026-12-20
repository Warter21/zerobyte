# Zerobyte Home Assistant Integration

A custom Home Assistant integration for Zerobyte, a modern Restic-based backup system.  
This integration provides compact, attribute-based sensors for Sources (formerly "Volumes"), Repositories, and Backups, plus action buttons and an update entity.  
Each Zerobyte entity appears as one HA sensor, with detailed information exposed via attributes.

---

## 🚀 Features

- Source sensors (formerly Volumes) with storage metrics  
- Action buttons: run / stop / apply retention for backups, doctor for repositories  
- Update entity showing when a newer Zerobyte server release exists  
- Re-authentication flow for expired or revoked API keys / changed passwords  
- Repository sensors with snapshot and compression data  
- Backup sensors with last/next run info  
- Dynamic MDI icons  
- Clean attribute-based design  
- Unified automation for monitoring and alerts  
- Optional Lovelace dashboard

---

## 📦 Installation

1. Copy the integration folder into:

```
/config/custom_components/zerobyte/
```

2. Restart Home Assistant  
3. Go to:  
   **Settings → Devices & Services → Add Integration → Zerobyte**

---

## 🔐 Authentication

This integration supports two authentication methods:

- **Username / password** — works with any Zerobyte version
- **API key** — requires **Zerobyte server v0.40.0 or newer**, since API key management was introduced in that release. Create a key under **Settings → API Keys** in your Zerobyte instance, then select "API key" during setup.

---

## 🔌 API Structure

The integration uses the Zerobyte API to fetch:

- Sources (`/api/v1/volumes`, falls back to `/api/v1/sources`)  
- Repositories  
- Backups  
- Snapshot metadata  

All data is normalized into a clean Python structure before being exposed to Home Assistant.

---

## 🧩 Entities Overview

### **Source Sensors** (formerly Volume Sensors)
- State: volume status  
- Attributes: total, used, free, backend, path  

### **Repository Sensors**
- State: repository status  
- Attributes: snapshot count, last snapshot, compression stats  

### **Backup Sensors**
- State: last backup status  
- Attributes: last run, next run, source (`volume` kept as deprecated alias), repository, cron, retention  

### **Buttons**
- Per backup: *Run now*, *Stop*, *Apply retention*
- Per repository: *Run doctor* (unlock / check / repair index)

### **Update entity**
- Installed vs. latest Zerobyte server version (notification only)

> Existing entities keep their `unique_id`/`entity_id` (`zerobyte_volume_*`); only the friendly name changes to *Zerobyte Source – …*.

---

## 🔒 Zerobyte ≥ 0.44.1 and username/password login

Zerobyte enforces CSRF protection on session-authenticated write requests. When using username/password:
the reverse proxy must pass the `Origin` header, and the exact address configured in this integration
(e.g. `http://192.168.1.10:4096`) must be `BASE_URL` or listed in Zerobyte's `TRUSTED_ORIGINS`.
**API key authentication is exempt** and is the recommended method.

---

## 📄 License

MIT License
