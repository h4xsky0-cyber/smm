"""NEXORA SMM Flask application factory."""
from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler

import click
from flask import Flask, current_app, render_template, request
from flask_login import current_user, logout_user

from config import Config
from app.extensions import csrf, db, limiter, login_manager, migrate


def create_app(config_object=Config) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)
    if not app.config.get("SECRET_KEY") and not app.config.get("TESTING"):
        raise RuntimeError("SECRET_KEY must be set in the environment before starting NEXORA SMM.")
    if app.config.get("APP_ENV") == "production" and not app.config.get("TESTING") and not app.config.get("SQLALCHEMY_DATABASE_URI", "").startswith(("postgresql://", "postgresql+psycopg://")):
        raise RuntimeError("Production requires PostgreSQL. Set DATABASE_URL to a PostgreSQL connection URL.")

    os.makedirs(app.instance_path, exist_ok=True)
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    login_manager.session_protection = "strong"
    csrf.init_app(app)
    limiter.init_app(app)

    from app.models import User

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from app.routes.public import public_bp
    from app.routes.auth import auth_bp
    from app.routes.user import user_bp
    from app.routes.admin import admin_bp
    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(user_bp, url_prefix="/app")
    app.register_blueprint(admin_bp, url_prefix="/admin")

    @app.before_request
    def enforce_account_status():
        if current_user.is_authenticated and not current_user.is_active:
            logout_user()
            from flask import flash, redirect, url_for
            flash("This account is currently suspended. Contact support for assistance.", "warning")
            return redirect(url_for("auth.login"))
        # Emergency maintenance switch remains bypassable for active administrators.
        if request.path not in {"/healthz", "/readyz"} and not request.path.startswith(("/static/", "/admin", "/auth/login", "/auth/logout")):
            try:
                from app.models import WebsiteSetting
                setting = WebsiteSetting.query.filter_by(key="maintenance_mode").first()
                enabled = bool(setting and setting.value.strip().lower() in {"on", "true", "1", "enabled"})
                if enabled and not (current_user.is_authenticated and current_user.is_admin):
                    return render_template("errors/error.html", code=503, message="The platform is under scheduled maintenance. Please check back soon."), 503
            except Exception:
                db.session.rollback()

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' https: data:; style-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; script-src 'self' https://cdn.jsdelivr.net https://cdn.jsdelivr.net/npm/chart.js; font-src 'self' https://cdn.jsdelivr.net data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        if request.is_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    @app.context_processor
    def inject_shell_data():
        unread = 0
        if current_user.is_authenticated:
            from app.models import Notification
            unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        announcement = ""
        configured_site_name = "NEXORA SMM"
        contact_email = ""
        tagline = "Grow Smarter. Manage Better."
        try:
            from app.models import WebsiteSetting
            values = {item.key: item.value for item in WebsiteSetting.query.filter(WebsiteSetting.key.in_(["announcement", "site_name", "tagline", "contact_email"])).all()}
            announcement = values.get("announcement", "")
            configured_site_name = values.get("site_name") or configured_site_name
            tagline = values.get("tagline") or tagline
            contact_email = values.get("contact_email", "")
        except Exception:
            db.session.rollback()
        return {"unread_notifications": unread, "site_name": configured_site_name, "site_tagline": tagline, "site_announcement": announcement, "site_contact_email": contact_email}

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("errors/error.html", code=400, message="The request could not be processed."), 400

    @app.errorhandler(401)
    def unauthorized(error):
        return render_template("errors/error.html", code=401, message="Please sign in to continue."), 401

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/error.html", code=403, message="You do not have permission to access this page."), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/error.html", code=404, message="The page you requested could not be found."), 404

    @app.errorhandler(405)
    def method_not_allowed(error):
        return render_template("errors/error.html", code=405, message="That action is not supported here."), 405

    @app.errorhandler(429)
    def too_many_requests(error):
        return render_template("errors/error.html", code=429, message="Too many requests. Please try again later."), 429

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()
        current_app.logger.exception("Unhandled server error", exc_info=error)
        return render_template("errors/error.html", code=500, message="An unexpected error occurred. Please try again."), 500

    @app.errorhandler(503)
    def unavailable(error):
        return render_template("errors/error.html", code=503, message="The service is temporarily unavailable."), 503

    @app.cli.command("seed-reference-data")
    def seed_reference_data():
        """Seed platform names, service categories, and disabled payment methods."""
        from app.models import bootstrap_reference_data
        bootstrap_reference_data()
        click.echo("Reference data is ready.")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--username", prompt=True)
    @click.option("--display-name", prompt="Display name")
    @click.password_option()
    def create_admin(email, username, display_name, password):
        """Create the first administrator interactively; no default credentials exist."""
        from app.models import User, AdminRole, Wallet
        from sqlalchemy import func
        if User.query.filter(func.lower(User.email) == email.lower()).first():
            raise click.ClickException("An account with that email already exists.")
        if User.query.filter(func.lower(User.username) == username.lower()).first():
            raise click.ClickException("That username is already in use.")
        if len(password) < 12 or len(password) > 128:
            raise click.ClickException("Administrator password must be 12–128 characters.")
        user = User(email=email.strip().lower(), username=username.strip().lower(), display_name=display_name.strip(), role="admin")
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        db.session.add(AdminRole(user_id=user.id, role_name="super_admin", permissions=["*"]))
        db.session.add(Wallet(user_id=user.id))
        db.session.commit()
        click.echo(f"Administrator created: {user.email}")


    if not app.testing:
        handler = RotatingFileHandler(os.path.join(app.instance_path, "nexora.log"), maxBytes=1_000_000, backupCount=3)
        handler.setLevel(logging.INFO)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        app.logger.addHandler(handler)

    return app
