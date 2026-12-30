"""Common validation, access-control, and presentation helpers."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import urlparse

from flask import abort, current_app, redirect, url_for
from flask_login import current_user


def parse_money(value: str | int | float | Decimal, *, allow_zero: bool = False) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid amount.") from None
    if not amount.is_finite() or amount < 0 or (amount == 0 and not allow_zero):
        raise ValueError("Amount must be greater than zero.")
    if amount > Decimal("99999999.99"):
        raise ValueError("Amount is above the allowed limit.")
    return amount


def safe_http_url(value: str) -> bool:
    try:
        parsed = urlparse((value or "").strip())
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc) and " " not in value
    except (TypeError, ValueError):
        return False


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login", next="/admin"))
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def owner_or_admin(record, owner_field="user_id"):
    if not current_user.is_authenticated:
        abort(401)
    if not current_user.is_admin and getattr(record, owner_field) != current_user.id:
        abort(404)


def log_admin_action(action: str, target_type: str = "system", target_id: int | None = None, details: str = ""):
    from app.models import AdminLog
    from app.extensions import db

    if not current_user.is_authenticated or not current_user.is_admin:
        return
    db.session.add(AdminLog(
        admin_id=current_user.id,
        action=action[:100],
        target_type=target_type[:50],
        target_id=target_id,
        details=details[:1000],
        ip_address=(__import__("flask").request.remote_addr or "")[:64],
    ))


def integration_status(config_key: str) -> tuple[bool, str]:
    configured = bool(current_app.config.get(config_key))
    return configured, "Configured" if configured else "Integration not configured"


def valid_username(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9._-]{2,50}", value or ""))
