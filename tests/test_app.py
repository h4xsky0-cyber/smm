from decimal import Decimal

from app.extensions import db
from app.models import Deposit, PaymentMethod, User, Wallet, WalletTransaction
from app.services.wallet import WalletError, approve_deposit


def login(client, email="person@example.com"):
    return client.post("/auth/login", data={"email": email, "password": "Strong-pass-123"}, follow_redirects=True)


def test_health_and_readiness(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200


def test_registration_hashes_password_and_creates_wallet(client, app):
    response = client.post("/auth/register", data={
        "display_name": "New User", "username": "newcreator", "email": "new@example.com",
        "password": "Strong-pass-123", "confirm_password": "Strong-pass-123",
    }, follow_redirects=True)
    assert response.status_code == 200
    with app.app_context():
        user = User.query.filter_by(email="new@example.com").one()
        assert user.password_hash != "Strong-pass-123"
        assert user.password_hash.startswith("$argon2id$")
        assert Wallet.query.filter_by(user_id=user.id).count() == 1


def test_login_and_logout(client, user_id):
    response = login(client)
    assert response.status_code == 200
    assert b"Welcome back" in response.data or b"Your workspace" in response.data
    response = client.post("/auth/logout", follow_redirects=True)
    assert response.status_code == 200


def test_user_cannot_access_admin_dashboard(client, user_id):
    login(client)
    response = client.get("/admin/")
    assert response.status_code == 403


def test_deposit_approval_credits_exactly_once(app, user_id, admin_id):
    with app.app_context():
        method = PaymentMethod.query.filter_by(name="bKash").one()
        method.enabled = True
        method.account_label = "01XXXXXXXXX"
        method.instructions = "Test instructions"
        deposit = Deposit(user_id=user_id, payment_method_id=method.id, amount=Decimal("250.00"),
                          transaction_id="NXR-TEST-0001", status="pending")
        db.session.add(deposit)
        db.session.commit()
        transaction = approve_deposit(deposit.id, admin_id, "Checked against provider record")
        assert transaction.amount == Decimal("250.00")
        wallet = Wallet.query.filter_by(user_id=user_id).one()
        assert wallet.available_balance == Decimal("250.00")
        assert WalletTransaction.query.filter_by(deposit_id=deposit.id).count() == 1
        try:
            approve_deposit(deposit.id, admin_id, "Duplicate attempt")
            assert False, "Expected duplicate approval to be rejected"
        except WalletError:
            pass
        assert Wallet.query.filter_by(user_id=user_id).one().available_balance == Decimal("250.00")
        assert WalletTransaction.query.filter_by(deposit_id=deposit.id).count() == 1


def test_profile_url_requires_http_and_is_owned(client, app, user_id):
    login(client)
    from app.models import SocialPlatform
    with app.app_context():
        platform_id = SocialPlatform.query.filter_by(slug="tiktok").one().id
    response = client.post("/app/accounts", data={"platform_id": platform_id, "username": "creator_01", "profile_url": "javascript:alert(1)"}, follow_redirects=True)
    assert b"valid public profile URL" in response.data
    response = client.post("/app/accounts", data={"platform_id": platform_id, "username": "creator_01", "profile_url": "https://www.tiktok.com/@creator_01"}, follow_redirects=True)
    assert response.status_code == 200
    with app.app_context():
        from app.models import SocialAccount
        assert SocialAccount.query.filter_by(user_id=user_id, username="creator_01").count() == 1


def test_ready_endpoint_does_not_expose_credentials(client):
    response = client.get("/readyz")
    assert b"SECRET_KEY" not in response.data
    assert b"DATABASE_URL" not in response.data


def test_transaction_id_duplicate_rejected(client, app, user_id):
    login(client)
    with app.app_context():
        method = PaymentMethod.query.filter_by(name="Nagad").one()
        method.enabled = True
        method.account_label = "Personal"
        method.instructions = "Send to configured account"
        db.session.add(Deposit(user_id=user_id, payment_method_id=method.id, amount=Decimal("100.00"), transaction_id="DUPLICATE-1"))
        db.session.commit()
        method_id = method.id
    response = client.post("/app/wallet", data={"payment_method_id": method_id, "amount": "100", "transaction_id": "duplicate-1"}, follow_redirects=True)
    assert b"already been submitted" in response.data


def test_sqlalchemy_mappers_configure_without_ambiguous_user_deposit_join(app):
    from sqlalchemy.orm import configure_mappers

    with app.app_context():
        configure_mappers()
        relationship = User.__mapper__.relationships["deposits"]
        assert {column.name for column in relationship.local_columns} == {"id"}
        assert {column.name for column in relationship.remote_side} == {"user_id"}
