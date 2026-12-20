"""Zerobyte API client."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

LOGIN_PATH = "/api/auth/sign-in/username"
# Zerobyte 0.44+ calls "volumes" "sources" in the UI. The REST path is probed:
# the first one that answers is cached and used for the rest of the session.
SOURCES_PATHS = ("/api/v1/volumes", "/api/v1/sources")
REPOSITORIES_PATH = "/api/v1/repositories"
BACKUPS_PATH = "/api/v1/backups"
SYSTEM_UPDATES_PATH = "/api/v1/system/updates"
SYSTEM_INFO_PATH = "/api/v1/system/info"

_AUTH_RETRY_DELAYS = (5, 15, 30)  # seconds


class ZerobyteAuthError(Exception):
    pass


class ZerobyteConnectionError(Exception):
    pass


class ZerobyteNotFoundError(ZerobyteConnectionError):
    """HTTP 404 from the server."""


class ZerobyteClient:
    """Async Zerobyte API client.

    Supports two authentication modes:
    - Cookie-based session auth (username + password)
    - API key auth (static key sent on every request via the x-api-key header)
    """

    def __init__(
        self,
        host: str,
        session: aiohttp.ClientSession,
        username: str | None = None,
        password: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self._host = host.rstrip("/")
        self._username = username
        self._password = password
        self._api_key = api_key
        self._session = session
        self._sources_path = SOURCES_PATHS[0]

    @property
    def uses_api_key(self) -> bool:
        """Return True if this client authenticates via API key."""
        return bool(self._api_key)

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------
    async def authenticate(self) -> None:
        if self.uses_api_key:
            await self._verify_api_key()
            return

        url = f"{self._host}{LOGIN_PATH}"
        payload = {"username": self._username, "password": self._password}
        # Zerobyte >= 0.44.1 enforces CSRF checks on session-authenticated writes.
        headers = {"Origin": self._host}

        last_error: Exception | None = None
        attempts = [0] + list(_AUTH_RETRY_DELAYS)

        for delay in attempts:
            if delay:
                await asyncio.sleep(delay)

            try:
                async with self._session.post(url, json=payload, headers=headers) as resp:
                    if resp.status == 401:
                        raise ZerobyteAuthError("Invalid credentials")
                    if resp.status == 429:
                        text = await resp.text()
                        last_error = ZerobyteConnectionError(f"Login rate-limited (429): {text}")
                        continue
                    if resp.status not in (200, 201):
                        text = await resp.text()
                        raise ZerobyteConnectionError(f"Login failed ({resp.status}): {text}")
                    return

            except (ZerobyteAuthError, ZerobyteConnectionError):
                raise
            except aiohttp.ClientConnectorError as err:
                raise ZerobyteConnectionError(f"Cannot connect to {self._host}") from err

        raise last_error or ZerobyteConnectionError("Login failed after retries")

    async def _verify_api_key(self) -> None:
        """Lightweight check that the API key is accepted by the server."""
        await self._list_sources()

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------
    async def _request(
        self, method: str, path: str, *, _retry: bool = True
    ) -> Any:
        url = f"{self._host}{path}"
        headers = {"Origin": self._host} if method != "GET" else None
        try:
            async with self._session.request(method, url, headers=headers) as resp:
                if resp.status == 401:
                    if self.uses_api_key:
                        # A static (or expired) API key won't become valid on retry.
                        raise ZerobyteAuthError("Invalid, expired or revoked API key")
                    if not _retry:
                        raise ZerobyteAuthError("Session rejected by server")
                    await self.authenticate()
                    return await self._request(method, path, _retry=False)
                if resp.status == 404:
                    raise ZerobyteNotFoundError(f"{method} {path} not found")
                if resp.status >= 400:
                    text = await resp.text()
                    raise ZerobyteConnectionError(
                        f"{method} {path} failed ({resp.status}): {text[:200]}"
                    )
                if resp.content_type == "application/json":
                    return await resp.json()
                return None
        except aiohttp.ClientConnectorError as err:
            raise ZerobyteConnectionError(f"Cannot connect to {self._host}") from err
        except aiohttp.ClientError as err:
            raise ZerobyteConnectionError(str(err)) from err

    async def _get(self, path: str) -> Any:
        return await self._request("GET", path)

    async def _post(self, path: str) -> Any:
        return await self._request("POST", path)

    # ------------------------------------------------------------------
    # Sources (formerly "volumes")
    # ------------------------------------------------------------------
    async def _list_sources(self) -> list[dict]:
        candidates = [self._sources_path] + [
            p for p in SOURCES_PATHS if p != self._sources_path
        ]
        for path in candidates:
            try:
                raw = await self._get(path)
            except ZerobyteNotFoundError:
                continue
            self._sources_path = path
            return raw
        raise ZerobyteConnectionError("Neither /volumes nor /sources endpoint found")

    async def get_sources(self) -> list[dict]:
        raw = await self._list_sources()
        result: list[dict] = []

        for src in raw:
            name = src.get("shortId") or src.get("name")

            try:
                detail = await self._get(f"{self._sources_path}/{name}")

                # Zerobyte API structure:
                # { "volume": {...}, "statfs": {...} }
                src.update(detail.get("volume") or detail.get("source") or {})
                src["statfs"] = detail.get("statfs", {})

            except ZerobyteAuthError:
                raise
            except Exception:
                src["statfs"] = {}

            result.append(src)

        return result

    # ------------------------------------------------------------------
    # Repositories
    # ------------------------------------------------------------------
    async def get_repositories(self) -> list[dict]:
        repos = await self._get(REPOSITORIES_PATH)

        for r in repos:
            rid = r.get("shortId") or r.get("id")

            try:
                detail = await self.get_repository_detail(rid)
                r.update(detail)
            except ZerobyteAuthError:
                raise
            except Exception:
                pass

            try:
                snaps = await self.get_repository_snapshots(rid)
                r["snapshots"] = snaps
            except ZerobyteAuthError:
                raise
            except Exception:
                r["snapshots"] = []

            # Newer Zerobyte versions (0.29+/0.30+) compute storage and compression
            # statistics in the background and serve them from a separate endpoint.
            try:
                stats = await self.get_repository_stats(rid)
                if isinstance(stats, dict) and stats:
                    r["stats"] = stats
            except ZerobyteAuthError:
                raise
            except Exception:
                _LOGGER.debug("No stats for repository %s", rid, exc_info=True)

        return repos

    async def get_repository_detail(self, repo_id: str) -> dict:
        return await self._get(f"{REPOSITORIES_PATH}/{repo_id}")

    async def get_repository_snapshots(self, repo_id: str) -> list[dict]:
        return await self._get(f"{REPOSITORIES_PATH}/{repo_id}/snapshots")

    async def get_repository_stats(self, repo_id: str) -> dict:
        return await self._get(f"{REPOSITORIES_PATH}/{repo_id}/stats") or {}

    async def run_repository_doctor(self, repo_id: str) -> None:
        """Start the asynchronous doctor (unlock / check / repair index)."""
        await self._post(f"{REPOSITORIES_PATH}/{repo_id}/doctor")

    # ------------------------------------------------------------------
    # Backups
    # ------------------------------------------------------------------
    async def get_backups(self) -> list[dict]:
        return await self._get(BACKUPS_PATH)

    async def get_backup_detail(self, backup_id: str) -> dict:
        return await self._get(f"{BACKUPS_PATH}/{backup_id}")

    async def run_backup(self, backup_id: str) -> None:
        await self._post(f"{BACKUPS_PATH}/{backup_id}/run")

    async def stop_backup(self, backup_id: str) -> None:
        await self._post(f"{BACKUPS_PATH}/{backup_id}/stop")

    async def forget_backup(self, backup_id: str) -> None:
        """Apply the schedule's retention policy now."""
        await self._post(f"{BACKUPS_PATH}/{backup_id}/forget")

    # ------------------------------------------------------------------
    # System
    # ------------------------------------------------------------------
    async def get_system_updates(self) -> dict:
        return await self._get(SYSTEM_UPDATES_PATH) or {}

    async def get_system_info(self) -> dict:
        return await self._get(SYSTEM_INFO_PATH) or {}

    @staticmethod
    def format_ts(ts: int | None) -> str | None:
        if ts is None:
            return None
        try:
            if ts > 1e10:
                ts = ts / 1000
            return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
        except Exception:
            return None
