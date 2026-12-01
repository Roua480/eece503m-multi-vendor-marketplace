import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from gateway import create_app
from gateway.models import Charge, db
from shared.payments import MAX_CENTS, canonical_json, request_hash, verify_result

TOKEN = "test-token-" * 5
SIGNING_KEY = "test-signing-" * 5
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PAYLOAD = {
    "test_card_label": "TEST-APPROVE",
    "amount_cents": 1234,
    "currency": "USD",
    "idempotency_key": "gateway-test-key-01",
}


@pytest.fixture
def gateway_app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'gateway.db').as_posix()}",
            "GATEWAY_API_TOKEN": TOKEN,
            "PAYMENT_SIGNING_KEY": SIGNING_KEY,
        }
    )
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.engine.dispose()


def charge(app, payload):
    return app.test_client().post("/api/charges", json=payload, headers=AUTH)


def test_gateway_has_independent_db_and_authenticates_before_parsing(gateway_app):
    assert set(db.metadata.tables) == {"charges"}
    client = gateway_app.test_client()
    assert client.get("/healthz").json["service"] == "gateway"
    for header in (None, "Bearer wrong", f"Basic {TOKEN}", f"Bearer {SIGNING_KEY}"):
        headers = {"Authorization": header} if header else {}
        response = client.post(
            "/api/charges", data=b"{", content_type="application/json", headers=headers
        )
        assert response.status_code == 401
        assert response.json["error"]["code"] == "unauthorized"
    with gateway_app.app_context():
        assert not list(db.session.scalars(select(Charge)))


@pytest.mark.parametrize(
    ("body", "media_type", "status"),
    [
        (b"{", "application/json", 400),
        (b'{"currency":"USD","currency":"USD"}', "application/json", 400),
        (b'{"amount_cents":NaN}', "application/json", 400),
        (b"\xff", "application/json", 400),
        (b"{}", "text/plain", 415),
        (b" " * (64 * 1024 + 1), "application/json", 413),
    ],
    ids=["malformed", "duplicate-field", "non-finite", "non-utf8", "media-type", "oversized"],
)
def test_invalid_charge_transport(gateway_app, body, media_type, status):
    result = gateway_app.test_client().post(
        "/api/charges", data=body, content_type=media_type, headers=AUTH
    )
    assert result.status_code == status
    assert result.json["error"]["request_id"] == result.headers["X-Request-ID"]


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {**PAYLOAD, "status": "Approved"},
        {**PAYLOAD, "amount_cents": True},
        {**PAYLOAD, "amount_cents": 1.0},
        {**PAYLOAD, "amount_cents": -1},
        {**PAYLOAD, "amount_cents": MAX_CENTS + 1},
        {**PAYLOAD, "currency": "EUR"},
        {**PAYLOAD, "test_card_label": "test-approve"},
        {**PAYLOAD, "idempotency_key": "short"},
        {**PAYLOAD, "idempotency_key": "a" * 129},
        {**PAYLOAD, "idempotency_key": "!" * 16},
    ],
)
def test_invalid_charge_input_never_persists(gateway_app, payload):
    response = gateway_app.test_client().post(
        "/api/charges", data=canonical_json(payload), content_type="application/json", headers=AUTH
    )
    assert response.status_code == 422
    with gateway_app.app_context():
        assert not list(db.session.scalars(select(Charge)))


@pytest.mark.parametrize(
    ("label", "status", "amount"),
    [("TEST-APPROVE", "Approved", MAX_CENTS), ("TEST-DECLINE", "Declined", 0)],
)
def test_charge_persists_and_replays_across_app_instances(gateway_app, label, status, amount):
    payload = {**PAYLOAD, "test_card_label": label, "amount_cents": amount}
    response = charge(gateway_app, payload)
    assert response.status_code == 200
    payment = verify_result(response.json, payload, SIGNING_KEY)
    assert payment["status"] == status
    second_app = create_app(gateway_app.config)
    try:
        replay = charge(second_app, dict(reversed(list(payload.items()))))
        assert replay.status_code == 200
        assert replay.json == response.json
        for change in (
            {"amount_cents": 1},
            {"test_card_label": "TEST-DECLINE" if amount else "TEST-APPROVE"},
        ):
            conflict = charge(second_app, {**payload, **change})
            assert conflict.status_code == 409
            assert conflict.json["error"]["code"] == "conflict"
        with second_app.app_context():
            stored = db.session.scalars(select(Charge)).one()
            assert (stored.id, stored.status, stored.amount_cents, stored.request_hash) == (
                payment["charge_id"],
                status,
                amount,
                request_hash(payload),
            )
    finally:
        with second_app.app_context():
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


def test_failed_commit_rolls_back_and_returns_safe_error(gateway_app, monkeypatch, caplog):
    def fail_commit():
        raise OperationalError("private SQL", None, ValueError("private driver detail"))

    with monkeypatch.context() as patch:
        patch.setattr(db.session, "commit", fail_commit)
        response = charge(gateway_app, PAYLOAD)
    assert response.status_code == 500
    assert response.json["error"]["code"] == "internal_error"
    assert "private" not in response.get_data(as_text=True)
    assert "private" not in caplog.text
    with gateway_app.app_context():
        assert not list(db.session.scalars(select(Charge)))
    assert charge(gateway_app, PAYLOAD).status_code == 200


@pytest.mark.parametrize("chunked", [False, True])
@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_gateway_payload_boundary_after_real_waitress_parsing(gateway_app, chunked, offset):
    import json

    from tests.test_startup_limits import parse_wire_body

    limit = 64 * 1024
    size = limit + offset
    raw = json.dumps(PAYLOAD).encode()
    raw += b" " * (size - len(raw))
    parser = parse_wire_body(limit, raw, chunked=chunked)
    assert parser.completed and parser.error is None
    assert parser.headers["CONTENT_LENGTH"] == str(size)
    forwarded = parser.get_body_stream().read()
    parser.close()
    response = gateway_app.test_client().post(
        "/api/charges", data=forwarded, content_type="application/json", headers=AUTH
    )
    assert response.status_code == (413 if offset > 0 else 200)
    with gateway_app.app_context():
        assert len(list(db.session.scalars(select(Charge)))) == (0 if offset > 0 else 1)
