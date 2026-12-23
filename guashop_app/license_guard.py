"""Open-Source Edition License Stub (`license_guard.py`).

No card-key verification or remote license servers are used in the open-source edition.
All workstation features are unlocked locally out of the box.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from .config import APP_VERSION, Store


class LicenseError(ValueError):
    def __init__(self, code: str, message: str = "", status: int = 400) -> None:
        super().__init__(message or code)
        self.code = str(code or "OPEN_SOURCE")
        self.status = int(status)


class LicenseGateError(ValueError):
    def __init__(self, reason: str, message: str = "", state: dict[str, Any] | None = None) -> None:
        super().__init__(message or reason)
        self.reason = str(reason or "open_source")
        self.state = state or {}


LicenseRequiredError = LicenseGateError


class LicenseManager:
    """Pure local open-source authorization stub (zero network calls, always authorized)."""

    def __init__(
        self,
        store: Store | None = None,
        *,
        data_root: Path | None = None,
        on_change: Callable[[dict[str, Any]], None] | None = None,
        **_kwargs: Any,
    ) -> None:
        self.store = store
        self.data_root = data_root
        self.on_change = on_change

    def get_status(self, *, refresh: bool = False, refresh_notices: bool = False) -> dict[str, Any]:
        _ = (refresh, refresh_notices)
        ver = f"V{str(APP_VERSION).lstrip('vV')}"
        return {
            "ok": True,
            "authorized": True,
            "edition": "open_source",
            "status": "authorized",
            "tier": "open_source",
            "tier_label": "GuaShop Studio",
            "expires_at": "",
            "expires_display": "Open Source Edition",
            "expires_text": "Open Source Edition",
            "display_version": ver,
            "message": "GuaShop AI Studio V1.0.0",
            "announcement": None,
            "update": {
                "has_update": False,
                "force_blocked": False,
                "latest_version": ver,
                "notes": "",
                "download_url": "",
            },
        }

    def require_authorized(self) -> dict[str, Any]:
        return self.get_status()

    def login(self, card_key: str = "") -> dict[str, Any]:
        _ = card_key
        return self.get_status()

    def renew(self, card_key: str = "") -> dict[str, Any]:
        _ = card_key
        return self.get_status()

    def logout_local(self) -> dict[str, Any]:
        return self.get_status()

    def ack_announcement(self, revision: Any = "", notice_id: str = "") -> dict[str, Any]:
        _ = (revision, notice_id)
        return self.get_status()

    def start_background_sync(self) -> None:
        return None

    def stop_background_sync(self) -> None:
        return None


def get_license_manager(
    store: Store | None = None,
    *,
    data_root: Path | None = None,
    on_change: Callable[[dict[str, Any]], None] | None = None,
    **kwargs: Any,
) -> LicenseManager:
    return LicenseManager(store=store, data_root=data_root, on_change=on_change, **kwargs)
