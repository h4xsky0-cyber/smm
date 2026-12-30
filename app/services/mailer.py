"""Optional standard-library SMTP sender and signed account tokens."""
from __future__ import annotations

import smtplib
from email.message import EmailMessage
from flask import current_app
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="nexora-account-actions")


def make_token(user_id: int, purpose: str) -> str:
    return _serializer().dumps({"uid": user_id, "purpose": purpose})


def read_token(token: str, purpose: str, max_age: int = 3600):
    try:
        data = _serializer().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if data.get("purpose") != purpose:
        return None
    return data.get("uid")


def send_account_email(recipient: str, subject: str, body: str) -> bool:
    cfg = current_app.config
    if not all([cfg.get("MAIL_SERVER"), cfg.get("MAIL_USERNAME"), cfg.get("MAIL_PASSWORD"), cfg.get("MAIL_DEFAULT_SENDER")]):
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["MAIL_DEFAULT_SENDER"]
    msg["To"] = recipient
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=15) as server:
            if cfg.get("MAIL_USE_TLS"):
                server.starttls()
            server.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
            server.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException):
        current_app.logger.exception("Account email delivery failed")
        return False
