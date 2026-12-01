from types import SimpleNamespace

from sqlalchemy import select

from marketplace.models import User, db
from tests.conftest import csrf
from tests.test_accounts import REGISTRATION


def signup(client, path, data):
    return client.post(f"/api/auth/register{path}", json=data, headers=csrf(client))


def test_signup_code_creates_only_a_verified_buyer_and_signs_in(app, client, monkeypatch):
    app.config["REQUIRE_SIGNUP_EMAIL"] = True
    delivered = {}
    monkeypatch.setattr("marketplace.signup_email.send_code", delivered.__setitem__)
    address = "new@example.com"
    assert signup(client, "/code", {"email": address}).status_code == 202
    assert signup(client, "/code", {"email": address}).status_code == 429
    assert client.get("/api/auth/me").status_code == 401
    with app.app_context():
        assert db.session.scalar(select(User).where(User.email == address)) is None
    assert (
        signup(app.test_client(), "", REGISTRATION | {"code": delivered[address]}).status_code
        == 422
    )
    assert signup(client, "", REGISTRATION | {"code": delivered[address]}).status_code == 201
    signed_in = client.get("/api/auth/me")
    assert signed_in.status_code == 200
    assert signed_in.json["user"]["roles"] == ["Buyer"]


def test_signup_code_expires_and_caps_guesses(app, client, monkeypatch):
    app.config["REQUIRE_SIGNUP_EMAIL"] = True
    clock = [100_000]
    monkeypatch.setattr(
        "marketplace.signup_email.time", type("Clock", (), {"time": lambda: clock[0]})
    )
    codes = iter((42, 44, 45))
    monkeypatch.setattr("marketplace.signup_email.secrets.randbelow", lambda limit: next(codes))
    monkeypatch.setattr("marketplace.signup_email.send_code", lambda *args: None)
    assert signup(client, "/code", {"email": REGISTRATION["email"]}).status_code == 202
    for _ in range(5):
        assert signup(client, "", REGISTRATION | {"code": "000043"}).status_code == 422
    assert signup(client, "", REGISTRATION | {"code": "000042"}).status_code == 422
    clock[0] += 60
    assert signup(app.test_client(), "/code", {"email": REGISTRATION["email"]}).status_code == 429
    assert signup(client, "/code", {"email": REGISTRATION["email"]}).status_code == 202
    assert signup(client, "", REGISTRATION | {"code": "000042"}).status_code == 422
    clock[0] += 600
    assert signup(client, "", REGISTRATION | {"code": "000045"}).status_code == 422


def test_send_failure_allows_same_browser_retry_without_leaking_provider_output(
    app, client, monkeypatch
):
    app.config.update(REQUIRE_SIGNUP_EMAIL=True, RESEND_API_KEY="test-sending-key")
    clock = [100_000]
    monkeypatch.setattr("marketplace.signup_email.time", SimpleNamespace(time=lambda: clock[0]))
    sent = []

    def send(url, **kwargs):
        sent.append(kwargs)
        return SimpleNamespace(status_code=500 if len(sent) == 1 else 200, text="private")

    monkeypatch.setattr("marketplace.signup_email.requests.post", send)
    response = signup(client, "/code", {"email": "new@example.com"})
    assert response.status_code == 503 and b"private" not in response.data
    assert sent[0]["json"]["from"] == "Souq <login@souq.business>"
    assert sent[0]["timeout"] == (3, 5)
    clock[0] += 60
    assert signup(client, "/code", {"email": "new@example.com"}).status_code == 202
