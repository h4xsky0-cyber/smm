"""Atomic wallet operations. Always call inside a request or CLI app context."""
from __future__ import annotations

from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Deposit, Wallet, WalletTransaction, utcnow


class WalletError(Exception):
    pass


def get_or_create_wallet(user_id: int) -> Wallet:
    wallet = Wallet.query.filter_by(user_id=user_id).first()
    if wallet is None:
        wallet = Wallet(user_id=user_id, available_balance=Decimal("0.00"))
        db.session.add(wallet)
        db.session.flush()
    return wallet


def approve_deposit(deposit_id: int, admin_id: int, note: str = "") -> WalletTransaction:
    """Credit once. PostgreSQL row locks and unique deposit_id protect concurrent reviews."""
    deposit = db.session.execute(
        select(Deposit).where(Deposit.id == deposit_id).with_for_update()
    ).scalar_one_or_none()
    if deposit is None:
        raise WalletError("Deposit not found.")
    if deposit.status != "pending":
        raise WalletError("Only pending deposits can be reviewed.")
    wallet = db.session.execute(
        select(Wallet).where(Wallet.user_id == deposit.user_id).with_for_update()
    ).scalar_one_or_none()
    if wallet is None:
        wallet = Wallet(user_id=deposit.user_id, available_balance=Decimal("0.00"))
        db.session.add(wallet)
        db.session.flush()
    if WalletTransaction.query.filter_by(deposit_id=deposit.id).first():
        raise WalletError("This deposit has already been credited.")
    deposit.status = "approved"
    deposit.admin_note = note.strip()[:1000]
    deposit.verified_by = admin_id
    deposit.verified_at = utcnow()
    wallet.available_balance = (Decimal(wallet.available_balance) + Decimal(deposit.amount)).quantize(Decimal("0.01"))
    txn = WalletTransaction(
        wallet_id=wallet.id,
        user_id=deposit.user_id,
        amount=deposit.amount,
        transaction_type="deposit",
        description=f"Verified {deposit.payment_method.name} deposit",
        status="completed",
        reference=f"deposit:{deposit.id}",
        deposit_id=deposit.id,
        admin_id=admin_id,
    )
    db.session.add(txn)
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise WalletError("Deposit credit was already recorded or conflicted. Refresh and review its status.") from exc
    return txn


def reject_deposit(deposit_id: int, admin_id: int, note: str) -> Deposit:
    deposit = db.session.execute(
        select(Deposit).where(Deposit.id == deposit_id).with_for_update()
    ).scalar_one_or_none()
    if deposit is None:
        raise WalletError("Deposit not found.")
    if deposit.status != "pending":
        raise WalletError("Only pending deposits can be rejected.")
    if not note.strip():
        raise WalletError("A reason is required when rejecting a deposit.")
    deposit.status = "rejected"
    deposit.admin_note = note.strip()[:1000]
    deposit.verified_by = admin_id
    deposit.verified_at = utcnow()
    db.session.commit()
    return deposit


def debit_for_order(user_id: int, service_id: int, requirements: str = ""):
    from app.models import Order, Service

    service = Service.query.filter_by(id=service_id, enabled=True, availability="available").with_for_update().first()
    if service is None:
        raise WalletError("This service is unavailable.")
    wallet = db.session.execute(
        select(Wallet).where(Wallet.user_id == user_id).with_for_update()
    ).scalar_one_or_none()
    if wallet is None or Decimal(wallet.available_balance) < Decimal(service.price):
        raise WalletError("Insufficient wallet balance. Submit a deposit request first.")
    amount = Decimal(service.price).quantize(Decimal("0.01"))
    wallet.available_balance = (Decimal(wallet.available_balance) - amount).quantize(Decimal("0.01"))
    order = Order(user_id=user_id, service_id=service.id, amount=amount, requirements_text=requirements.strip()[:3000])
    db.session.add(order)
    db.session.flush()
    if amount > 0:
        db.session.add(WalletTransaction(
            wallet_id=wallet.id,
            user_id=user_id,
            amount=-amount,
            transaction_type="spend",
            description=f"Service order #{order.id}: {service.title}",
            status="completed",
            reference=f"order:{order.id}",
        ))
    db.session.commit()
    return order


def refund_order(order_id: int, admin_id: int, reason: str):
    from app.models import Order

    order = db.session.execute(select(Order).where(Order.id == order_id).with_for_update()).scalar_one_or_none()
    if order is None:
        raise WalletError("Order not found.")
    if order.status == "refunded":
        raise WalletError("This order has already been refunded.")
    wallet = db.session.execute(select(Wallet).where(Wallet.user_id == order.user_id).with_for_update()).scalar_one_or_none()
    if wallet is None:
        raise WalletError("User wallet not found.")
    if WalletTransaction.query.filter_by(reference=f"refund:order:{order.id}").first():
        raise WalletError("Refund already exists.")
    amount = Decimal(order.amount)
    wallet.available_balance = (Decimal(wallet.available_balance) + amount).quantize(Decimal("0.01"))
    order.status = "refunded"
    db.session.add(WalletTransaction(
        wallet_id=wallet.id, user_id=order.user_id, amount=amount,
        transaction_type="refund", description=f"Refund order #{order.id}: {reason[:150]}",
        status="completed", reference=f"refund:order:{order.id}", admin_id=admin_id,
    ))
    db.session.commit()
    return order
