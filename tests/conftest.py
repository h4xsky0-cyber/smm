import pytest
from app import create_app
from config import TestConfig
from app.extensions import db
from app.models import bootstrap_reference_data


@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        bootstrap_reference_data()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def create_user(app, email="person@example.com", username="person", role="user"):
    from app.models import User, Wallet
    with app.app_context():
        user = User(email=email, username=username, display_name="Test Person", role=role)
        user.set_password("Strong-pass-123")
        db.session.add(user)
        db.session.flush()
        db.session.add(Wallet(user_id=user.id))
        db.session.commit()
        return user.id


@pytest.fixture()
def user_id(app):
    return create_user(app)


@pytest.fixture()
def admin_id(app):
    return create_user(app, email="admin@example.com", username="adminperson", role="admin")
