"""Administrator-only management routes with audit logging."""
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for, abort
from sqlalchemy import desc, func, or_, select

from app.extensions import db
from app.models import (AccountVerification, AdminLog, Campaign, Deposit, Notification,
                        Order, PaymentMethod, Service, SocialAccount, SupportMessage, SupportTicket,
                        User, Wallet, WalletTransaction, WebsiteSetting, utcnow)
from app.services.wallet import WalletError, approve_deposit, get_or_create_wallet, refund_order, reject_deposit
from app.utils import admin_required, log_admin_action, parse_money, safe_http_url

admin_bp = Blueprint("admin", __name__)


@admin_bp.get("/")
@admin_required
def dashboard():
    total_users = User.query.count()
    stats = {
        "total_users": total_users,
        "active_users": User.query.filter_by(status="active").count(),
        "suspended_users": User.query.filter_by(status="suspended").count(),
        "pending_deposits": Deposit.query.filter_by(status="pending").count(),
        "approved_deposits": Deposit.query.filter_by(status="approved").count(),
        "campaigns": Campaign.query.count(),
        "active_campaigns": Campaign.query.filter_by(status="active").count(),
        "completed_campaigns": Campaign.query.filter_by(status="completed").count(),
        "revenue": abs(db.session.query(func.coalesce(func.sum(WalletTransaction.amount), 0)).filter(WalletTransaction.transaction_type == "spend").scalar() or 0),
    }
    recent_logs = AdminLog.query.order_by(desc(AdminLog.created_at)).limit(12).all()
    return render_template("admin/dashboard.html", stats=stats, recent_logs=recent_logs)


@admin_bp.get("/users")
@admin_required
def users():
    query = User.query
    search = (request.args.get("q") or "").strip()
    status = request.args.get("status", "")
    if search:
        like = f"%{search}%"
        query = query.filter(or_(User.email.ilike(like), User.username.ilike(like), User.display_name.ilike(like)))
    if status in {"active", "suspended"}:
        query = query.filter_by(status=status)
    page = query.order_by(desc(User.created_at)).paginate(page=request.args.get("page", 1, type=int), per_page=20, error_out=False)
    return render_template("admin/users.html", page=page, search=search, status=status)


@admin_bp.post("/users/<int:user_id>/<action>")
@admin_required
def user_action(user_id, action):
    user = User.query.get_or_404(user_id)
    if user.id == __import__("flask_login").current_user.id:
        flash("You cannot suspend your own administrator account.", "warning")
    elif action not in {"activate", "suspend"}:
        abort(404)
    else:
        user.status = "active" if action == "activate" else "suspended"
        log_admin_action(f"user_{action}", "user", user.id, f"Status changed to {user.status}")
        db.session.commit()
        flash(f"User {user.username} is now {user.status}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.get("/users/<int:user_id>")
@admin_required
def user_detail(user_id):
    user = User.query.get_or_404(user_id)
    wallet = get_or_create_wallet(user.id)
    db.session.commit()
    transactions = WalletTransaction.query.filter_by(user_id=user.id).order_by(desc(WalletTransaction.created_at)).limit(50).all()
    deposits = Deposit.query.filter_by(user_id=user.id).order_by(desc(Deposit.created_at)).limit(30).all()
    campaigns = Campaign.query.filter_by(user_id=user.id).order_by(desc(Campaign.created_at)).limit(30).all()
    orders = Order.query.filter_by(user_id=user.id).order_by(desc(Order.created_at)).limit(30).all()
    return render_template("admin/user_detail.html", user=user, wallet=wallet, transactions=transactions, deposits=deposits, campaigns=campaigns, orders=orders)


@admin_bp.post("/users/<int:user_id>/wallet-adjust")
@admin_required
def wallet_adjust(user_id):
    user = User.query.get_or_404(user_id)
    amount_raw = request.form.get("amount", "")
    reason = (request.form.get("reason") or "").strip()
    try:
        amount = parse_money(amount_raw)
        direction = request.form.get("direction")
        if direction not in {"credit", "debit"}:
            raise ValueError("Choose credit or debit.")
        if direction == "debit":
            amount = -amount
        if not reason:
            raise ValueError("A reason is required for every administrator balance adjustment.")
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("admin.user_detail", user_id=user.id))
    wallet = db.session.execute(select(Wallet).where(Wallet.user_id == user.id).with_for_update()).scalar_one_or_none()
    if wallet is None:
        wallet = get_or_create_wallet(user.id)
    new_balance = (Decimal(wallet.available_balance) + amount).quantize(Decimal("0.01"))
    if new_balance < 0:
        flash("Adjustment would create a negative balance.", "danger")
    else:
        wallet.available_balance = new_balance
        reference = f"admin-adjust:{__import__('uuid').uuid4().hex}"
        db.session.add(WalletTransaction(wallet_id=wallet.id, user_id=user.id, amount=amount,
                                          transaction_type="adjustment", description=f"Admin adjustment: {reason[:180]}",
                                          status="completed", reference=reference,
                                          admin_id=__import__("flask_login").current_user.id))
        log_admin_action("wallet_adjustment", "user", user.id, f"{amount} | {reason}")
        db.session.commit()
        flash("Wallet adjustment recorded with an audit entry.", "success")
    return redirect(url_for("admin.user_detail", user_id=user.id))


@admin_bp.get("/accounts")
@admin_required
def accounts():
    rows = SocialAccount.query.order_by(desc(SocialAccount.created_at)).paginate(page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
    return render_template("admin/accounts.html", page=rows)


@admin_bp.post("/accounts/<int:account_id>/review")
@admin_required
def review_account(account_id):
    account = SocialAccount.query.get_or_404(account_id)
    status = request.form.get("status")
    note = (request.form.get("note") or "").strip()
    if status not in {"verified", "rejected"}:
        abort(400)
    account.verification_status = status
    account.verified_at = utcnow() if status == "verified" else None
    latest = AccountVerification.query.filter_by(social_account_id=account.id, status="pending").order_by(desc(AccountVerification.created_at)).first()
    if latest:
        latest.status = status
        latest.note = note[:500]
        latest.reviewed_by = __import__("flask_login").current_user.id
        latest.reviewed_at = utcnow()
    db.session.add(Notification(user_id=account.user_id, title="Account review updated", message=f"Your {account.platform.name} profile review is {status}. {note}", category="account"))
    log_admin_action("account_review", "social_account", account.id, status)
    db.session.commit()
    flash("Account review saved. This is an internal profile review, not a platform verification badge.", "success")
    return redirect(url_for("admin.accounts"))


@admin_bp.route("/services", methods=["GET", "POST"])
@admin_required
def services():
    if request.method == "POST":
        try:
            title = (request.form.get("title") or "").strip()
            description = (request.form.get("description") or "").strip()
            price = parse_money(request.form.get("price", ""), allow_zero=True)
            duration = request.form.get("duration_days", type=int) or 1
            if not title or len(title) > 140 or not description or duration < 1 or duration > 365:
                raise ValueError("Title, description and a duration from 1 to 365 days are required.")
            service = Service(title=title, description=description[:5000], platform=request.form.get("platform", "all")[:30],
                              price=price, duration_days=duration,
                              requirements=(request.form.get("requirements") or "")[:3000],
                              delivery_info=(request.form.get("delivery_info") or "")[:3000],
                              availability="available", enabled=True)
            db.session.add(service)
            log_admin_action("service_created", "service", None, title)
            db.session.commit()
            flash("Service created.", "success")
            return redirect(url_for("admin.services"))
        except ValueError as exc:
            flash(str(exc), "danger")
    rows = Service.query.order_by(desc(Service.created_at)).all()
    return render_template("admin/services.html", services=rows)


@admin_bp.route("/services/<int:service_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_service(service_id):
    service = Service.query.get_or_404(service_id)
    if request.method == "POST":
        try:
            price = parse_money(request.form.get("price", ""), allow_zero=True)
            duration = request.form.get("duration_days", type=int) or 1
            title = (request.form.get("title") or "").strip()
            description = (request.form.get("description") or "").strip()
            if not title or not description or duration < 1 or duration > 365:
                raise ValueError("Provide a title, description and valid duration.")
            service.title = title[:140]
            service.description = description[:5000]
            service.price = price
            service.duration_days = duration
            service.platform = request.form.get("platform", "all")[:30]
            service.requirements = (request.form.get("requirements") or "")[:3000]
            service.delivery_info = (request.form.get("delivery_info") or "")[:3000]
            log_admin_action("service_updated", "service", service.id, service.title)
            db.session.commit()
            flash("Service updated.", "success")
            return redirect(url_for("admin.services"))
        except ValueError as exc:
            flash(str(exc), "danger")
    return render_template("admin/service_edit.html", service=service)


@admin_bp.post("/services/<int:service_id>/<action>")
@admin_required
def service_action(service_id, action):
    service = Service.query.get_or_404(service_id)
    if action == "toggle":
        service.enabled = not service.enabled
        log_admin_action("service_toggled", "service", service.id, f"enabled={service.enabled}")
    elif action == "delete":
        if Order.query.filter_by(service_id=service.id).first():
            service.enabled = False
            service.availability = "unavailable"
            flash("Service has order history, so it was disabled rather than deleted.", "warning")
        else:
            db.session.delete(service)
            flash("Service deleted.", "success")
        log_admin_action("service_deleted_or_disabled", "service", service.id, action)
    else:
        abort(404)
    db.session.commit()
    return redirect(url_for("admin.services"))


@admin_bp.get("/campaigns")
@admin_required
def campaigns():
    rows = Campaign.query.order_by(desc(Campaign.created_at)).paginate(page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
    return render_template("admin/campaigns.html", page=rows)


@admin_bp.post("/campaigns/<int:campaign_id>/review")
@admin_required
def review_campaign(campaign_id):
    campaign = Campaign.query.get_or_404(campaign_id)
    action = request.form.get("action")
    note = (request.form.get("admin_note") or "").strip()
    if campaign.status != "pending" or action not in {"approve", "reject"}:
        flash("Only pending campaigns can be approved or rejected.", "warning")
    else:
        campaign.status = "approved" if action == "approve" else "rejected"
        campaign.admin_note = note[:1000]
        if action == "approve":
            campaign.started_at = utcnow()
        db.session.add(Notification(user_id=campaign.user_id, title=f"Campaign {campaign.status}", message=f"Campaign #{campaign.id}: {note or campaign.status}", category="campaign"))
        log_admin_action("campaign_review", "campaign", campaign.id, campaign.status)
        db.session.commit()
        flash(f"Campaign {campaign.status}.", "success")
    return redirect(url_for("admin.campaigns"))


@admin_bp.post("/campaigns/<int:campaign_id>/status")
@admin_required
def update_campaign_status(campaign_id):
    campaign = Campaign.query.get_or_404(campaign_id)
    status = request.form.get("status")
    allowed = {"approved", "active", "paused", "completed", "cancelled", "rejected"}
    if status not in allowed or campaign.status == "pending":
        flash("Invalid campaign status transition.", "danger")
    else:
        campaign.status = status
        if status == "completed":
            campaign.completed_at = utcnow()
        db.session.add(Notification(user_id=campaign.user_id, title="Campaign status updated", message=f"Campaign #{campaign.id} is now {status}.", category="campaign"))
        log_admin_action("campaign_status", "campaign", campaign.id, status)
        db.session.commit()
        flash("Campaign status updated.", "success")
    return redirect(url_for("admin.campaigns"))


@admin_bp.get("/deposits")
@admin_required
def deposits():
    rows = Deposit.query.order_by(desc(Deposit.created_at)).paginate(page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
    return render_template("admin/deposits.html", page=rows)


@admin_bp.post("/deposits/<int:deposit_id>/review")
@admin_required
def review_deposit(deposit_id):
    action = request.form.get("action")
    note = (request.form.get("note") or "").strip()
    try:
        if action == "approve":
            # Admin confirms independently in the payment provider before taking this action.
            approve_deposit(deposit_id, __import__("flask_login").current_user.id, note)
            deposit = Deposit.query.get(deposit_id)
            db.session.add(Notification(user_id=deposit.user_id, title="Deposit approved", message=f"Deposit #{deposit.id} was manually verified and credited.", category="payment"))
            log_admin_action("deposit_approved", "deposit", deposit.id, note or "Manual provider verification recorded")
            db.session.commit()
            flash("Deposit approved and credited once.", "success")
        elif action == "reject":
            deposit = reject_deposit(deposit_id, __import__("flask_login").current_user.id, note)
            db.session.add(Notification(user_id=deposit.user_id, title="Deposit rejected", message=f"Deposit #{deposit.id}: {note}", category="payment"))
            log_admin_action("deposit_rejected", "deposit", deposit.id, note)
            db.session.commit()
            flash("Deposit rejected. Wallet was not changed.", "success")
        else:
            abort(400)
    except WalletError as exc:
        db.session.rollback()
        flash(str(exc), "warning")
    return redirect(url_for("admin.deposits"))


@admin_bp.route("/payments", methods=["GET", "POST"])
@admin_required
def payments():
    if request.method == "POST":
        method = PaymentMethod.query.get_or_404(request.form.get("method_id", type=int))
        try:
            fee = Decimal(request.form.get("fee_percent", "0")).quantize(Decimal("0.01"))
            if fee < 0 or fee > 100:
                raise ValueError("Fee must be between 0 and 100 percent.")
            method.account_label = (request.form.get("account_label") or "").strip()[:80]
            method.instructions = (request.form.get("instructions") or "").strip()[:3000]
            method.fee_percent = fee
            method.enabled = request.form.get("enabled") == "on" and bool(method.account_label and method.instructions)
            log_admin_action("payment_method_updated", "payment_method", method.id, f"enabled={method.enabled}")
            db.session.commit()
            flash("Payment method settings saved.", "success")
        except (ValueError, ArithmeticError):
            flash("Enter a valid fee percentage.", "danger")
    methods = PaymentMethod.query.order_by(PaymentMethod.name).all()
    return render_template("admin/payments.html", methods=methods)


@admin_bp.get("/orders")
@admin_required
def orders():
    rows = Order.query.order_by(desc(Order.created_at)).paginate(page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
    return render_template("admin/orders.html", page=rows)


@admin_bp.post("/orders/<int:order_id>/status")
@admin_required
def order_status(order_id):
    order = Order.query.get_or_404(order_id)
    status = request.form.get("status")
    if status not in {"pending", "in_progress", "completed", "cancelled"} or order.status == "refunded":
        flash("Invalid order status.", "danger")
    else:
        order.status = status
        log_admin_action("order_status", "order", order.id, status)
        db.session.commit()
        db.session.add(Notification(user_id=order.user_id, title="Order status updated", message=f"Order #{order.id} is now {status}.", category="order"))
        db.session.commit()
        flash("Order status updated.", "success")
    return redirect(url_for("admin.orders"))


@admin_bp.post("/orders/<int:order_id>/refund")
@admin_required
def order_refund(order_id):
    reason = (request.form.get("reason") or "").strip()
    try:
        if not reason:
            raise WalletError("A refund reason is required.")
        order = refund_order(order_id, __import__("flask_login").current_user.id, reason)
        db.session.add(Notification(user_id=order.user_id, title="Order refunded", message=f"Order #{order.id} was refunded to your wallet.", category="payment"))
        log_admin_action("order_refund", "order", order.id, reason)
        db.session.commit()
        flash("Refund recorded in the wallet ledger.", "success")
    except WalletError as exc:
        db.session.rollback()
        flash(str(exc), "warning")
    return redirect(url_for("admin.orders"))


@admin_bp.get("/support")
@admin_required
def support():
    rows = SupportTicket.query.order_by(desc(SupportTicket.updated_at)).paginate(page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
    return render_template("admin/support.html", page=rows)


@admin_bp.route("/support/<int:ticket_id>", methods=["GET", "POST"])
@admin_required
def ticket_detail(ticket_id):
    ticket = SupportTicket.query.get_or_404(ticket_id)
    if request.method == "POST":
        action = request.form.get("action", "reply")
        if action == "reply":
            message = (request.form.get("message") or "").strip()
            if not message or len(message) > 5000:
                flash("Reply must be between 1 and 5,000 characters.", "danger")
            else:
                ticket.status = "in_progress"
                db.session.add(SupportMessage(ticket_id=ticket.id, sender_id=__import__("flask_login").current_user.id,
                                               message=message, is_admin_reply=True))
                db.session.add(Notification(user_id=ticket.user_id, title="Support replied", message=f"There is a new reply on ticket #{ticket.id}.", category="support", target_url=url_for("user.ticket_detail", ticket_id=ticket.id)))
                log_admin_action("support_reply", "ticket", ticket.id)
                db.session.commit()
                flash("Reply sent.", "success")
        elif action in {"close", "reopen"}:
            ticket.status = "closed" if action == "close" else "open"
            ticket.priority = request.form.get("priority", ticket.priority) if request.form.get("priority") in {"low", "normal", "high", "urgent"} else ticket.priority
            log_admin_action("support_ticket_status", "ticket", ticket.id, ticket.status)
            db.session.commit()
            flash(f"Ticket {ticket.status}.", "success")
        return redirect(url_for("admin.ticket_detail", ticket_id=ticket.id))
    return render_template("admin/ticket_detail.html", ticket=ticket)


@admin_bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        contact_url = (request.form.get("contact_url") or "").strip()
        if contact_url and not safe_http_url(contact_url):
            flash("Contact URL must use a valid http:// or https:// address.", "danger")
            return redirect(url_for("admin.settings"))
        keys = ["site_name", "tagline", "contact_email", "contact_url", "announcement", "maintenance_mode", "privacy_text", "terms_text"]
        for key in keys:
            item = WebsiteSetting.query.filter_by(key=key).first()
            if not item:
                item = WebsiteSetting(key=key, value="")
                db.session.add(item)
            item.value = (request.form.get(key) or "")[:10000]
        log_admin_action("website_settings_updated", "website", None, "Site configuration updated")
        db.session.commit()
        flash("Website settings saved.", "success")
    values = {item.key: item.value for item in WebsiteSetting.query.all()}
    return render_template("admin/settings.html", values=values)


@admin_bp.get("/logs")
@admin_required
def logs():
    rows = AdminLog.query.order_by(desc(AdminLog.created_at)).paginate(page=request.args.get("page", 1, type=int), per_page=50, error_out=False)
    return render_template("admin/logs.html", page=rows)
