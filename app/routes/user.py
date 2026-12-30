"""Authenticated user workspace routes."""
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import desc, func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (AccountVerification, Campaign, CampaignReport, Deposit, Notification,
                        Order, PaymentMethod, Service, SocialAccount, SocialPlatform,
                        SupportMessage, SupportTicket, WalletTransaction, utcnow)
from app.services.wallet import WalletError, debit_for_order, get_or_create_wallet
from app.utils import parse_money, safe_http_url, valid_username

user_bp = Blueprint("user", __name__)


@user_bp.get("/")
@login_required
def dashboard():
    wallet = get_or_create_wallet(current_user.id)
    db.session.commit()
    campaigns = Campaign.query.filter_by(user_id=current_user.id)
    orders = Order.query.filter_by(user_id=current_user.id)
    deposits = Deposit.query.filter_by(user_id=current_user.id)
    recent_transactions = WalletTransaction.query.filter_by(user_id=current_user.id).order_by(desc(WalletTransaction.created_at)).limit(6).all()
    chart_transactions = list(reversed(recent_transactions))
    return render_template(
        "dashboard.html", wallet=wallet,
        stats={
            "campaigns": campaigns.count(),
            "active_campaigns": campaigns.filter(Campaign.status.in_(["approved", "active", "paused"])).count(),
            "completed_campaigns": campaigns.filter_by(status="completed").count(),
            "pending_requests": campaigns.filter_by(status="pending").count() + deposits.filter_by(status="pending").count(),
            "orders": orders.count(),
            "spending": abs(db.session.query(func.coalesce(func.sum(WalletTransaction.amount), 0)).filter_by(user_id=current_user.id, transaction_type="spend").scalar() or 0),
            "deposits": db.session.query(func.coalesce(func.sum(WalletTransaction.amount), 0)).filter_by(user_id=current_user.id, transaction_type="deposit").scalar() or 0,
        },
        recent_campaigns=Campaign.query.filter_by(user_id=current_user.id).order_by(desc(Campaign.created_at)).limit(5).all(),
        recent_transactions=recent_transactions,
        chart_labels=[item.created_at.strftime("%d %b") for item in chart_transactions],
        chart_values=[float(item.amount) for item in chart_transactions],
    )


@user_bp.route("/accounts", methods=["GET", "POST"])
@login_required
def accounts():
    platforms = SocialPlatform.query.filter_by(enabled=True).order_by(SocialPlatform.name).all()
    if request.method == "POST":
        platform = db.session.get(SocialPlatform, request.form.get("platform_id", type=int))
        username = (request.form.get("username") or "").strip().lstrip("@")
        profile_url = (request.form.get("profile_url") or "").strip()
        display_name = (request.form.get("display_name") or "").strip()
        if not platform or not platform.enabled:
            flash("Choose a supported platform.", "danger")
        elif not valid_username(username):
            flash("Enter a valid username (letters, numbers, dot, underscore, or hyphen).", "danger")
        elif not safe_http_url(profile_url):
            flash("Enter a valid public profile URL starting with http:// or https://.", "danger")
        elif SocialAccount.query.filter_by(user_id=current_user.id, platform_id=platform.id, username=username).first():
            flash("This account is already in your list.", "warning")
        else:
            account = SocialAccount(user_id=current_user.id, platform_id=platform.id, username=username,
                                    display_name=display_name[:120], profile_url=profile_url,
                                    connection_status="profile_only", verification_status="unverified")
            db.session.add(account)
            db.session.commit()
            flash("Profile saved. It is a profile link only; no password or session access was requested.", "success")
            return redirect(url_for("user.accounts"))
    rows = SocialAccount.query.filter_by(user_id=current_user.id).order_by(desc(SocialAccount.created_at)).all()
    return render_template("accounts.html", platforms=platforms, accounts=rows)


@user_bp.post("/accounts/<int:account_id>/edit")
@login_required
def edit_account(account_id):
    account = SocialAccount.query.filter_by(id=account_id, user_id=current_user.id).first_or_404()
    profile_url = (request.form.get("profile_url") or "").strip()
    display_name = (request.form.get("display_name") or "").strip()
    if not safe_http_url(profile_url):
        flash("Enter a valid profile URL.", "danger")
    else:
        account.profile_url = profile_url
        account.display_name = display_name[:120]
        db.session.commit()
        flash("Account profile updated.", "success")
    return redirect(url_for("user.accounts"))


@user_bp.post("/accounts/<int:account_id>/verify")
@login_required
def request_verification(account_id):
    account = SocialAccount.query.filter_by(id=account_id, user_id=current_user.id).first_or_404()
    if account.verification_status == "pending":
        flash("A verification request is already pending.", "info")
    else:
        account.verification_status = "pending"
        db.session.add(AccountVerification(social_account_id=account.id, status="pending", note="User requested review"))
        db.session.commit()
        flash("Verification review requested. This is a manual review, not a platform badge verification.", "success")
    return redirect(url_for("user.accounts"))


@user_bp.post("/accounts/<int:account_id>/delete")
@login_required
def delete_account(account_id):
    account = SocialAccount.query.filter_by(id=account_id, user_id=current_user.id).first_or_404()
    db.session.delete(account)
    db.session.commit()
    flash("Social profile removed.", "success")
    return redirect(url_for("user.accounts"))


@user_bp.route("/campaigns", methods=["GET", "POST"])
@login_required
def campaigns():
    if request.method == "POST":
        platform = (request.form.get("platform") or "").strip().lower()
        campaign_type = (request.form.get("campaign_type") or "").strip()
        objective = (request.form.get("objective") or "").strip()
        content_url = (request.form.get("content_url") or "").strip()
        account_id = request.form.get("social_account_id", type=int)
        duration = request.form.get("duration_days", type=int) or 7
        notes = (request.form.get("notes") or "").strip()
        try:
            budget = parse_money(request.form.get("budget", "0"), allow_zero=True)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("user.campaigns"))
        owned_account = None
        if account_id:
            owned_account = SocialAccount.query.filter_by(id=account_id, user_id=current_user.id).first()
        supported = {p.slug for p in SocialPlatform.query.filter_by(enabled=True).all()}
        if platform not in supported:
            flash("Choose a supported platform.", "danger")
        elif not campaign_type or not objective or len(objective) > 120:
            flash("Campaign type and a short objective are required.", "danger")
        elif content_url and not safe_http_url(content_url):
            flash("Content URL must be a valid public HTTP or HTTPS link.", "danger")
        elif account_id and not owned_account:
            flash("The selected account does not belong to you.", "danger")
        elif duration < 1 or duration > 365:
            flash("Duration must be between 1 and 365 days.", "danger")
        elif budget > Decimal("9999999.99"):
            flash("Budget is above the allowed limit.", "danger")
        else:
            campaign = Campaign(user_id=current_user.id, platform=platform, social_account_id=account_id,
                                content_url=content_url or None, campaign_type=campaign_type[:60],
                                objective=objective, budget=budget, duration_days=duration,
                                notes=notes[:3000], status="pending")
            db.session.add(campaign)
            db.session.flush()
            db.session.add(Notification(user_id=current_user.id, title="Campaign submitted", message=f"Campaign #{campaign.id} is waiting for review.", category="campaign", target_url=url_for("user.campaigns")))
            db.session.commit()
            flash("Campaign request submitted for review. No promotion or results are guaranteed by submission.", "success")
            return redirect(url_for("user.campaigns"))
    rows = Campaign.query.filter_by(user_id=current_user.id).order_by(desc(Campaign.created_at)).all()
    accounts = SocialAccount.query.filter_by(user_id=current_user.id).all()
    return render_template("campaigns.html", campaigns=rows, accounts=accounts)


@user_bp.post("/campaigns/<int:campaign_id>/<action>")
@login_required
def campaign_action(campaign_id, action):
    campaign = Campaign.query.filter_by(id=campaign_id, user_id=current_user.id).first_or_404()
    transitions = {"pause": {"active", "approved"}, "cancel": {"draft", "pending", "approved", "active", "paused"}}
    if action not in transitions or campaign.status not in transitions[action]:
        flash("That campaign action is not available for its current status.", "warning")
    else:
        campaign.status = "paused" if action == "pause" else "cancelled"
        db.session.commit()
        flash(f"Campaign {campaign.status}.", "success")
    return redirect(url_for("user.campaigns"))


@user_bp.post("/campaigns/<int:campaign_id>/reports")
@login_required
def add_campaign_report(campaign_id):
    campaign = Campaign.query.filter_by(id=campaign_id, user_id=current_user.id).first_or_404()
    metric_name = (request.form.get("metric_name") or "").strip()
    metric_value = (request.form.get("metric_value") or "").strip()
    note = (request.form.get("note") or "").strip()
    if not metric_name or not metric_value or len(metric_name) > 80 or len(metric_value) > 120:
        flash("Enter a metric name and value.", "danger")
    else:
        db.session.add(CampaignReport(campaign_id=campaign.id, metric_name=metric_name,
                                      metric_value=metric_value, source="user_submitted", note=note[:500]))
        db.session.commit()
        flash("Report entry saved and labelled as user-submitted data.", "success")
    return redirect(url_for("user.campaigns"))


@user_bp.get("/services")
@login_required
def services():
    rows = Service.query.filter_by(enabled=True, availability="available").order_by(Service.title).all()
    return render_template("services.html", services=rows)


@user_bp.post("/services/<int:service_id>/order")
@login_required
def order_service(service_id):
    requirements = (request.form.get("requirements") or "").strip()
    try:
        order = debit_for_order(current_user.id, service_id, requirements)
        db.session.add(Notification(user_id=current_user.id, title="Service order placed", message=f"Order #{order.id} was recorded. A provider must confirm delivery details.", category="order"))
        db.session.commit()
        flash(f"Order #{order.id} placed. The service provider must confirm delivery; no automatic result is claimed.", "success")
    except WalletError as exc:
        db.session.rollback()
        flash(str(exc), "warning")
    return redirect(url_for("user.services"))


@user_bp.get("/orders")
@login_required
def orders():
    rows = Order.query.filter_by(user_id=current_user.id).order_by(desc(Order.created_at)).all()
    return render_template("orders.html", orders=rows)


@user_bp.route("/wallet", methods=["GET", "POST"])
@login_required
def wallet():
    wallet_obj = get_or_create_wallet(current_user.id)
    methods = PaymentMethod.query.filter_by(enabled=True).order_by(PaymentMethod.name).all()
    if request.method == "POST":
        method = db.session.get(PaymentMethod, request.form.get("payment_method_id", type=int))
        transaction_id = (request.form.get("transaction_id") or "").strip().upper()
        sender = (request.form.get("sender_account") or "").strip()
        try:
            amount = parse_money(request.form.get("amount", ""))
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("user.wallet"))
        if not method or not method.enabled:
            flash("Select an enabled payment method.", "danger")
        elif len(transaction_id) < 6 or len(transaction_id) > 120:
            flash("Enter the transaction reference shown by your payment provider.", "danger")
        elif amount > Decimal("1000000.00"):
            flash("Deposit amount exceeds the per-request limit.", "danger")
        elif sender and (len(sender) != 4 or not sender.isdigit()):
            flash("For privacy, enter only the last 4 digits of the sender account.", "danger")
        elif Deposit.query.filter(func.lower(Deposit.transaction_id) == transaction_id.lower()).first():
            flash("That transaction ID has already been submitted.", "danger")
        else:
            deposit = Deposit(user_id=current_user.id, payment_method_id=method.id, amount=amount,
                              transaction_id=transaction_id, sender_account=sender[:40], status="pending")
            db.session.add(deposit)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash("That transaction ID has already been submitted.", "danger")
            else:
                db.session.add(Notification(user_id=current_user.id, title="Deposit request submitted", message=f"Deposit #{deposit.id} is pending manual verification.", category="payment"))
                db.session.commit()
                flash("Deposit request recorded as pending. Your wallet will change only after an administrator verifies it.", "success")
                return redirect(url_for("user.wallet"))
    transactions = WalletTransaction.query.filter_by(user_id=current_user.id).order_by(desc(WalletTransaction.created_at)).limit(100).all()
    deposits = Deposit.query.filter_by(user_id=current_user.id).order_by(desc(Deposit.created_at)).limit(50).all()
    totals = {"deposits": sum((t.amount for t in transactions if t.transaction_type == "deposit"), Decimal("0.00")),
              "spending": abs(sum((t.amount for t in transactions if t.transaction_type == "spend"), Decimal("0.00"))),
              "refunds": sum((t.amount for t in transactions if t.transaction_type == "refund"), Decimal("0.00"))}
    return render_template("wallet.html", wallet=wallet_obj, methods=methods, transactions=transactions, deposits=deposits, totals=totals)


@user_bp.route("/support", methods=["GET", "POST"])
@login_required
def support():
    if request.method == "POST":
        subject = (request.form.get("subject") or "").strip()
        category = (request.form.get("category") or "general").strip()
        message = (request.form.get("message") or "").strip()
        if not subject or len(subject) > 160 or len(message) < 5 or len(message) > 5000:
            flash("Enter a subject and a message between 5 and 5,000 characters.", "danger")
        elif category not in {"general", "payment", "campaign", "account", "technical"}:
            flash("Choose a valid ticket category.", "danger")
        else:
            ticket = SupportTicket(user_id=current_user.id, subject=subject, category=category)
            db.session.add(ticket)
            db.session.flush()
            db.session.add(SupportMessage(ticket_id=ticket.id, sender_id=current_user.id, message=message))
            db.session.commit()
            flash("Support ticket created.", "success")
            return redirect(url_for("user.ticket_detail", ticket_id=ticket.id))
    tickets = SupportTicket.query.filter_by(user_id=current_user.id).order_by(desc(SupportTicket.created_at)).all()
    return render_template("support.html", tickets=tickets)


@user_bp.route("/support/<int:ticket_id>", methods=["GET", "POST"])
@login_required
def ticket_detail(ticket_id):
    ticket = SupportTicket.query.filter_by(id=ticket_id, user_id=current_user.id).first_or_404()
    if request.method == "POST":
        message = (request.form.get("message") or "").strip()
        if ticket.status == "closed":
            flash("This ticket is closed. Open a new ticket for additional help.", "warning")
        elif not message or len(message) > 5000:
            flash("Message must be between 1 and 5,000 characters.", "danger")
        else:
            db.session.add(SupportMessage(ticket_id=ticket.id, sender_id=current_user.id, message=message))
            ticket.updated_at = utcnow()
            db.session.commit()
            flash("Reply sent.", "success")
            return redirect(url_for("user.ticket_detail", ticket_id=ticket.id))
    return render_template("ticket_detail.html", ticket=ticket)


@user_bp.get("/notifications")
@login_required
def notifications():
    rows = Notification.query.filter_by(user_id=current_user.id).order_by(desc(Notification.created_at)).limit(100).all()
    return render_template("notifications.html", notifications=rows)


@user_bp.post("/notifications/<int:notification_id>/read")
@login_required
def mark_notification_read(notification_id):
    notification = Notification.query.filter_by(id=notification_id, user_id=current_user.id).first_or_404()
    notification.is_read = True
    db.session.commit()
    return redirect(notification.target_url or url_for("user.notifications"))


@user_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        action = request.form.get("action", "profile")
        if action == "profile":
            display_name = (request.form.get("display_name") or "").strip()
            locale = request.form.get("locale", "en")
            theme = request.form.get("theme", "light")
            if len(display_name) < 2 or len(display_name) > 100 or locale not in {"en", "bn"} or theme not in {"light", "dark"}:
                flash("Check your profile settings.", "danger")
            else:
                current_user.display_name = display_name
                current_user.locale = locale
                current_user.theme = theme
                db.session.commit()
                flash("Settings updated.", "success")
        elif action == "password":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            confirm = request.form.get("confirm_password", "")
            if not current_user.check_password(current_password):
                flash("Current password is incorrect.", "danger")
            elif len(new_password) < 10 or len(new_password) > 128 or new_password != confirm:
                flash("New passwords must match and be at least 10 characters.", "danger")
            else:
                current_user.set_password(new_password)
                db.session.commit()
                flash("Password changed. Other active sessions may remain until they expire.", "success")
        elif action == "delete_request":
            current_user.deletion_requested_at = utcnow()
            db.session.commit()
            flash("Account deletion request recorded. Support will confirm identity and explain the retention process.", "info")
        return redirect(url_for("user.settings"))
    return render_template("settings.html")


@user_bp.get("/integrations")
@login_required
def integrations():
    from flask import current_app
    from app.integrations import integration_registry
    statuses = integration_registry(current_app.config)
    return render_template("integrations.html", statuses=statuses)


@user_bp.get("/analytics")
@login_required
def analytics():
    reports = CampaignReport.query.join(Campaign).filter(Campaign.user_id == current_user.id).order_by(desc(CampaignReport.created_at)).limit(100).all()
    groups = {"likes": [], "views": [], "followers": [], "other": []}
    for report in reports:
        key = report.metric_name.lower()
        if "like" in key:
            groups["likes"].append(report)
        elif "view" in key or "watch" in key or "play" in key:
            groups["views"].append(report)
        elif "follow" in key or "subscriber" in key:
            groups["followers"].append(report)
        else:
            groups["other"].append(report)
    return render_template("analytics.html", groups=groups)
