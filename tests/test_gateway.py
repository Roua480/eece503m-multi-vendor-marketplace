import pytest

from gateway import create_app
from gateway.models import db


def test_gateway_has_independent_db_and_authenticates_charge_stub(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'gateway.db').as_posix()}",
            "GATEWAY_API_TOKEN": "token-" * 10,
            "PAYMENT_SIGNING_KEY": "signing-" * 10,
        }
    )
    with app.app_context():
        db.create_all()
        assert set(db.metadata.tables) == {"charges"}
    client = app.test_client()
    assert client.get("/healthz").json["service"] == "gateway"
    assert client.post("/api/charges", json={}).status_code == 401
    assert (
        client.post("/api/charges", json={}, headers={"Authorization": "Bearer wrong"}).status_code
        == 401
    )
    assert (
        client.post(
            "/api/charges", json={}, headers={"Authorization": "Bearer " + "token-" * 10}
        ).status_code
        == 501
    )
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


def test_gateway_rejects_reused_or_missing_secrets():
    config = {
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "GATEWAY_API_TOKEN": "same-" * 10,
        "PAYMENT_SIGNING_KEY": "same-" * 10,
    }
    with pytest.raises(RuntimeError, match="must differ"):
        create_app(config)
    config["PAYMENT_SIGNING_KEY"] = None
    with pytest.raises(RuntimeError, match="32"):
        create_app(config)
