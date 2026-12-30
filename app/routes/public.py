"""Public pages and service discovery."""
from flask import Blueprint, Response, current_app, render_template
from sqlalchemy import text
from app.extensions import db
from app.models import Service, WebsiteSetting

public_bp = Blueprint("public", __name__)


@public_bp.get("/")
def index():
    services = Service.query.filter_by(enabled=True, availability="available").order_by(Service.created_at.desc()).limit(6).all()
    settings = {item.key: item.value for item in WebsiteSetting.query.all()}
    return render_template("index.html", services=services, settings=settings)


@public_bp.get("/healthz")
def healthz():
    return {"status": "ok", "service": "nexora-smm"}, 200


@public_bp.get("/readyz")
def readyz():
    try:
        db.session.execute(text("SELECT 1"))
        return {"status": "ready", "database": "connected"}, 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Readiness check failed")
        return {"status": "not_ready"}, 503


@public_bp.get("/robots.txt")
def robots():
    return Response("User-agent: *\nAllow: /\nDisallow: /app/\nDisallow: /admin/\n", mimetype="text/plain")


@public_bp.get("/sitemap.xml")
def sitemap():
    from flask import url_for
    urls = [url_for("public.index", _external=True), url_for("user.services", _external=True)]
    xml = "<?xml version='1.0' encoding='UTF-8'?>" + "<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>" + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>"
    return Response(xml, mimetype="application/xml")


@public_bp.get("/privacy")
def privacy():
    value = WebsiteSetting.query.filter_by(key="privacy_text").first()
    fallback = "Privacy content is being prepared by the site operator. NEXORA stores account details, public profile URLs, campaign requests, wallet ledger entries, and support messages needed to operate the service. Never submit platform passwords, OTPs, or session cookies. Contact the site operator for privacy requests."
    return render_template("legal.html", title="Privacy policy", body=value.value if value and value.value else "", fallback=fallback)


@public_bp.get("/terms")
def terms():
    value = WebsiteSetting.query.filter_by(key="terms_text").first()
    fallback = "Use this platform only for lawful, authorized social media planning and consulting. NEXORA does not provide fake followers, likes, views, bot engagement, or guaranteed outcomes. Campaign and service records are not proof of external platform delivery. Manual deposits are credited only after administrator verification. Actual advertising budgets, third-party charges, and service prices must be reviewed before payment."
    return render_template("legal.html", title="Terms of service", body=value.value if value and value.value else "", fallback=fallback)


@public_bp.get("/contact")
def contact():
    settings = {item.key: item.value for item in WebsiteSetting.query.all()}
    return render_template("contact.html", settings=settings)
