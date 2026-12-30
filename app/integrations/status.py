"""Honest integration capability registry.

Credentials are not treated as proof of OAuth approval or an active connection.
No API calls are attempted by this registry.
"""
from __future__ import annotations

INTEGRATION_CONFIG = {
    "TikTok": ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"),
    "Facebook": ("FACEBOOK_CLIENT_ID", "FACEBOOK_CLIENT_SECRET"),
    "Instagram": ("INSTAGRAM_CLIENT_ID", "INSTAGRAM_CLIENT_SECRET"),
    "YouTube": ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET"),
}


def integration_registry(config: dict) -> dict[str, dict[str, str | bool]]:
    report = {}
    for name, keys in INTEGRATION_CONFIG.items():
        present = all(bool(config.get(key)) for key in keys)
        report[name] = {
            "credentials_present": present,
            "connected": False,
            "status": "Credentials present; OAuth flow not implemented" if present else "Integration not configured",
            "message": "Client credentials do not prove platform approval or authorize analytics access.",
        }
    for name in ("Telegram", "X"):
        report[name] = {
            "credentials_present": False,
            "connected": False,
            "status": "Integration not configured",
            "message": "No API connection is implemented for this platform in this build.",
        }
    return report
