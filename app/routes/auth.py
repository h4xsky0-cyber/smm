"""Registration, login, logout, email verification, and password reset."""
from datetime import datetime, timezone
from urllib.parse import urlparse

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user, login_required
from sqlalchemy import func

from app.extensions import db, limiter
from app.forms import LoginForm, RegistrationForm
from app.models import User, Wallet, Notification
from app.services.mailer import make_token, read_token, send_account_email


auth_bp = Blueprint("auth", __name__)


def _safe_next(value: str | None) -> bool:
    if not value:
        return False
    # Reject scheme-relative, backslash-normalized, and control-character redirects.
    if "\\" in value or any(ord(char) < 32 for char in value):
        return False
    parsed = urlparse(value)
    return (
        not parsed.netloc
        and not parsed.scheme
        and parsed.path.startswith("/")
        and not parsed.path.startswith("//")
    )


@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per hour")
def register():
    if current_user.is_authenticated:
        return redirect(url_for("user.dashboard"))
    form = RegistrationForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        username = form.username.data.strip()
        if User.query.filter(func.lower(User.email) == email).first():
            flash("An account with this email already exists.", "danger")
        elif User.query.filter(func.lower(User.username) == username.lower()).first():
            flash("That username is already taken.", "danger")
        elif any(ch.isspace() for ch in username) or len(username) < 3:
            flash("Username must be at least 3 characters and contain no spaces.", "danger")
        else:
            user = User(email=email, username=username.lower(), display_name=form.display_name.data.strip())
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.flush()
            db.session.add(Wallet(user_id=user.id))
            db.session.add(Notification(user_id=user.id, title="Welcome to NEXORA SMM", message="Your workspace is ready. Add a public profile link or explore the service catalog.", category="welcome"))
            db.session.commit()
            if current_app.config.get("MAIL_SERVER"):
                token = make_token(user.id, "verify")
                link = url_for("auth.verify_email", token=token, _external=True)
                sent = send_account_email(user.email, "Verify your NEXORA SMM email", f"Open this link to verify your email: {link}")
                flash("Account created. " + ("A verification link was sent." if sent else "Email delivery failed; contact support or configure SMTP."), "success" if sent else "warning")
            else:
                flash("Account created. Email verification is not configured; basic account features remain available.", "success")
            login_user(user)
            return redirect(url_for("user.dashboard"))
    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("user.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter(func.lower(User.email) == form.email.data.strip().lower()).first()
        if user and user.check_password(form.password.data) and user.status == "active":
            user.last_login_at = datetime.now(timezone.utc)
            db.session.commit()
            login_user(user, remember=False, fresh=True)
            return redirect(request.args.get("next") if _safe_next(request.args.get("next")) else url_for("user.dashboard"))
        flash("Email or password is incorrect, or the account is inactive.", "danger")
    return render_template("auth/login.html", form=form)


@auth_bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been signed out.", "success")
    return redirect(url_for("public.index"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("3 per hour")
def forgot_password():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        user = User.query.filter(func.lower(User.email) == email).first()
        # Uniform response prevents account enumeration.
        if user and current_app.config.get("MAIL_SERVER"):
            token = make_token(user.id, "reset")
            link = url_for("auth.reset_password", token=token, _external=True)
            send_account_email(user.email, "Reset your NEXORA SMM password", f"This link expires in 60 minutes: {link}")
        flash("When the account exists and email is configured, a reset link will be sent. Check your mail setup if nothing arrives.", "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot_password.html")


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    user_id = read_token(token, "reset", max_age=3600)
    user = db.session.get(User, user_id) if user_id else None
    if not user or user.status != "active":
        flash("This password reset link is invalid or expired.", "danger")
        return redirect(url_for("auth.forgot_password"))
    if request.method == "POST":
        password = request.form.get("password", "")
        confirmation = request.form.get("confirm_password", "")
        if len(password) < 10 or len(password) > 128 or password != confirmation:
            flash("Use a matching password between 10 and 128 characters.", "danger")
        else:
            user.set_password(password)
            db.session.commit()
            flash("Password updated. Sign in with your new password.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html")


@auth_bp.get("/verify-email/<token>")
def verify_email(token):
    user_id = read_token(token, "verify", max_age=86400)
    user = db.session.get(User, user_id) if user_id else None
    if not user:
        flash("This verification link is invalid or expired.", "danger")
    else:
        user.email_verified = True
        db.session.commit()
        flash("Email address verified.", "success")
    return redirect(url_for("user.dashboard" if current_user.is_authenticated else "auth.login"))
