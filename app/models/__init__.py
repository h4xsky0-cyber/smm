"""SQLAlchemy data model for NEXORA SMM."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from flask_login import UserMixin
from werkzeug.security import check_password_hash
from sqlalchemy import CheckConstraint

from app.extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    username = db.Column(db.String(40), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    display_name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="user", index=True)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    email_verified = db.Column(db.Boolean, nullable=False, default=False)
    locale = db.Column(db.String(5), nullable=False, default="en")
    theme = db.Column(db.String(10), nullable=False, default="light")
    last_login_at = db.Column(db.DateTime(timezone=True))
    deletion_requested_at = db.Column(db.DateTime(timezone=True))

    social_accounts = db.relationship("SocialAccount", back_populates="user", cascade="all, delete-orphan")
    campaigns = db.relationship("Campaign", back_populates="user", cascade="all, delete-orphan")
    wallet = db.relationship("Wallet", back_populates="user", uselist=False, cascade="all, delete-orphan")
    deposits = db.relationship("Deposit", back_populates="user", foreign_keys="Deposit.user_id", cascade="all, delete-orphan")
    notifications = db.relationship("Notification", back_populates="user", cascade="all, delete-orphan")
    tickets = db.relationship("SupportTicket", back_populates="user", cascade="all, delete-orphan")
    orders = db.relationship("Order", back_populates="user", cascade="all, delete-orphan")

    @property
    def is_admin(self) -> bool:
        return self.role == "admin" and self.status == "active"

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    def set_password(self, raw_password: str) -> None:
        from argon2 import PasswordHasher
        self.password_hash = PasswordHasher().hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        from argon2 import PasswordHasher
        from argon2.exceptions import (InvalidHashError, VerificationError, VerifyMismatchError)
        try:
            return PasswordHasher().verify(self.password_hash, raw_password)
        except (InvalidHashError, VerificationError, VerifyMismatchError, ValueError):
            # Legacy hashes can be verified during migration; new passwords always use Argon2id.
            if self.password_hash.startswith(("pbkdf2:", "scrypt:")):
                return check_password_hash(self.password_hash, raw_password)
            return False


class AdminRole(TimestampMixin, db.Model):
    __tablename__ = "admin_roles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    role_name = db.Column(db.String(80), nullable=False, default="super_admin")
    permissions = db.Column(db.JSON, nullable=False, default=list)


class SocialPlatform(TimestampMixin, db.Model):
    __tablename__ = "social_platforms"
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(60), nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=True)


class SocialAccount(TimestampMixin, db.Model):
    __tablename__ = "social_accounts"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    platform_id = db.Column(db.Integer, db.ForeignKey("social_platforms.id"), nullable=False)
    username = db.Column(db.String(80), nullable=False)
    display_name = db.Column(db.String(120))
    profile_url = db.Column(db.String(500), nullable=False)
    profile_image_url = db.Column(db.String(500))
    connection_status = db.Column(db.String(30), nullable=False, default="profile_only")
    verification_status = db.Column(db.String(30), nullable=False, default="unverified")
    verified_at = db.Column(db.DateTime(timezone=True))
    user = db.relationship("User", back_populates="social_accounts")
    platform = db.relationship("SocialPlatform")
    __table_args__ = (db.UniqueConstraint("user_id", "platform_id", "username", name="uq_social_account_owner_platform_username"),)


class AccountVerification(TimestampMixin, db.Model):
    __tablename__ = "account_verifications"
    id = db.Column(db.Integer, primary_key=True)
    social_account_id = db.Column(db.Integer, db.ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending")
    note = db.Column(db.String(500))
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    reviewed_at = db.Column(db.DateTime(timezone=True))


class Category(TimestampMixin, db.Model):
    __tablename__ = "categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    slug = db.Column(db.String(120), unique=True, nullable=False)
    description = db.Column(db.String(500))
    enabled = db.Column(db.Boolean, nullable=False, default=True)


class Service(TimestampMixin, db.Model):
    __tablename__ = "services"
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"))
    title = db.Column(db.String(140), nullable=False)
    description = db.Column(db.Text, nullable=False)
    platform = db.Column(db.String(30), nullable=False, default="all")
    price = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    duration_days = db.Column(db.Integer, nullable=False, default=3)
    requirements = db.Column(db.Text, nullable=False, default="")
    availability = db.Column(db.String(20), nullable=False, default="available")
    delivery_info = db.Column(db.Text, nullable=False, default="Consultation or digital deliverable; no engagement guarantees.")
    enabled = db.Column(db.Boolean, nullable=False, default=True, index=True)
    category = db.relationship("Category")
    __table_args__ = (CheckConstraint("price >= 0", name="ck_service_price_nonnegative"),)


class Campaign(TimestampMixin, db.Model):
    __tablename__ = "campaigns"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    platform = db.Column(db.String(30), nullable=False)
    social_account_id = db.Column(db.Integer, db.ForeignKey("social_accounts.id"))
    content_url = db.Column(db.String(500))
    campaign_type = db.Column(db.String(60), nullable=False)
    objective = db.Column(db.String(120), nullable=False)
    budget = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    duration_days = db.Column(db.Integer, nullable=False, default=7)
    notes = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    admin_note = db.Column(db.String(1000))
    started_at = db.Column(db.DateTime(timezone=True))
    completed_at = db.Column(db.DateTime(timezone=True))
    user = db.relationship("User", back_populates="campaigns")
    social_account = db.relationship("SocialAccount")
    reports = db.relationship("CampaignReport", back_populates="campaign", cascade="all, delete-orphan")
    __table_args__ = (CheckConstraint("budget >= 0", name="ck_campaign_budget_nonnegative"),)


class CampaignReport(TimestampMixin, db.Model):
    __tablename__ = "campaign_reports"
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    metric_name = db.Column(db.String(80), nullable=False)
    metric_value = db.Column(db.String(120), nullable=False)
    source = db.Column(db.String(30), nullable=False, default="user_submitted")
    note = db.Column(db.String(500))
    campaign = db.relationship("Campaign", back_populates="reports")


class Order(TimestampMixin, db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id"), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    requirements_text = db.Column(db.Text, nullable=False, default="")
    user = db.relationship("User", back_populates="orders")
    service = db.relationship("Service")


class Deposit(TimestampMixin, db.Model):
    __tablename__ = "deposits"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    payment_method_id = db.Column(db.Integer, db.ForeignKey("payment_methods.id"), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    transaction_id = db.Column(db.String(120), nullable=False, unique=True, index=True)
    sender_account = db.Column(db.String(40), nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    admin_note = db.Column(db.String(1000))
    verified_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    verified_at = db.Column(db.DateTime(timezone=True))
    user = db.relationship("User", back_populates="deposits", foreign_keys=[user_id])
    payment_method = db.relationship("PaymentMethod")
    __table_args__ = (CheckConstraint("amount > 0", name="ck_deposit_amount_positive"),)


class Wallet(TimestampMixin, db.Model):
    __tablename__ = "wallets"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    available_balance = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    user = db.relationship("User", back_populates="wallet")
    transactions = db.relationship("WalletTransaction", back_populates="wallet", cascade="all, delete-orphan")
    __table_args__ = (CheckConstraint("available_balance >= 0", name="ck_wallet_balance_nonnegative"),)


class WalletTransaction(TimestampMixin, db.Model):
    __tablename__ = "wallet_transactions"
    id = db.Column(db.Integer, primary_key=True)
    wallet_id = db.Column(db.Integer, db.ForeignKey("wallets.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    amount = db.Column(db.Numeric(14, 2), nullable=False)
    transaction_type = db.Column(db.String(20), nullable=False)
    description = db.Column(db.String(300), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="completed")
    reference = db.Column(db.String(120), unique=True)
    deposit_id = db.Column(db.Integer, db.ForeignKey("deposits.id"), unique=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    wallet = db.relationship("Wallet", back_populates="transactions")
    __table_args__ = (CheckConstraint("amount != 0", name="ck_wallet_transaction_amount_nonzero"),)


class PaymentMethod(TimestampMixin, db.Model):
    __tablename__ = "payment_methods"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(40), nullable=False, unique=True)
    account_label = db.Column(db.String(80), nullable=False)
    instructions = db.Column(db.Text, nullable=False, default="Contact support for instructions.")
    fee_percent = db.Column(db.Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    enabled = db.Column(db.Boolean, nullable=False, default=False)


class Notification(TimestampMixin, db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(140), nullable=False)
    message = db.Column(db.String(1000), nullable=False)
    category = db.Column(db.String(40), nullable=False, default="general")
    target_url = db.Column(db.String(300))
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    user = db.relationship("User", back_populates="notifications")


class SupportTicket(TimestampMixin, db.Model):
    __tablename__ = "support_tickets"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    subject = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(40), nullable=False, default="general")
    priority = db.Column(db.String(20), nullable=False, default="normal")
    status = db.Column(db.String(20), nullable=False, default="open", index=True)
    user = db.relationship("User", back_populates="tickets")
    messages = db.relationship("SupportMessage", back_populates="ticket", cascade="all, delete-orphan", order_by="SupportMessage.created_at")


class SupportMessage(TimestampMixin, db.Model):
    __tablename__ = "support_messages"
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_admin_reply = db.Column(db.Boolean, nullable=False, default=False)
    ticket = db.relationship("SupportTicket", back_populates="messages")
    sender = db.relationship("User")


class WebsiteSetting(TimestampMixin, db.Model):
    __tablename__ = "website_settings"
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text, nullable=False, default="")


class AdminLog(TimestampMixin, db.Model):
    __tablename__ = "admin_logs"
    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    action = db.Column(db.String(100), nullable=False)
    target_type = db.Column(db.String(50), nullable=False)
    target_id = db.Column(db.Integer)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(64))
    admin = db.relationship("User")


# Create a consistent starter catalog only when the database is first initialized.
def bootstrap_reference_data() -> None:
    platforms = [("tiktok", "TikTok"), ("facebook", "Facebook"), ("instagram", "Instagram"),
                 ("youtube", "YouTube"), ("telegram", "Telegram"), ("x", "X")]
    for slug, name in platforms:
        if not SocialPlatform.query.filter_by(slug=slug).first():
            db.session.add(SocialPlatform(slug=slug, name=name))
    starter_categories = ["Profile Optimization", "Content Strategy", "Creative & Design", "Analytics & Consulting"]
    for name in starter_categories:
        slug = name.lower().replace(" & ", "-").replace(" ", "-")
        if not Category.query.filter_by(slug=slug).first():
            db.session.add(Category(name=name, slug=slug))
    for name in ["bKash", "Nagad", "Rocket"]:
        if not PaymentMethod.query.filter_by(name=name).first():
            db.session.add(PaymentMethod(name=name, account_label="Not configured", instructions="Payment instructions have not been configured by the administrator.", enabled=False))
    db.session.commit()
