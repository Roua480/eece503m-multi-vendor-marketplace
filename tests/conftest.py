"""Fast unit/HTTP fixtures use SQLite; PostgreSQL checks are separate and explicit."""

import pytest
from werkzeug.security import generate_password_hash

from marketplace import create_app
from marketplace.models import db
from marketplace.seed import DEMO_PASSWORD, seed


@pytest.fixture(scope="session")
def demo_hash():
    return generate_password_hash(DEMO_PASSWORD)


@pytest.fixture
def app(tmp_path, monkeypatch, demo_hash, request):
    monkeypatch.setattr("marketplace.seed.generate_password_hash", lambda value: demo_hash)
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-session-key-" * 4,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'marketplace.db').as_posix()}",
            "RATELIMIT_ENABLED": getattr(request, "param", False),
        }
    )
    with app.app_context():
        db.create_all()
        seed()
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client):
    response = client.get("/api/auth/csrf")
    assert response.status_code == 200
    return {"X-CSRFToken": response.json["csrf_token"]}


def login(client, account="buyer"):
    response = client.post(
        "/api/auth/login",
        json={"email": f"{account}@demo.local", "password": DEMO_PASSWORD},
        headers=csrf(client),
    )
    assert response.status_code == 200, response.json
    return response.json["user"]
