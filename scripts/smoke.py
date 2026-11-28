"""HTTP smoke test against the real Compose stack; standard library only."""

import http.cookiejar
import json
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://localhost:5000"


def main():
    jar = http.cookiejar.CookieJar()
    client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def request(path, payload=None, token=None):
        headers = {}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        if token:
            headers["X-CSRFToken"] = token
        req = urllib.request.Request(BASE + path, data=data, headers=headers)
        try:
            with client.open(req, timeout=15) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    status, body = request("/healthz")
    assert status == 200 and json.loads(body)["status"] == "ok"
    status, body = request("/")
    assert status == 200
    assert all(
        marker in body
        for marker in (
            b"Souq",
            b"Your everyday discoveries",
            b'id="collection"',
            b'name="q"',
        )
    ), "Expected the Souq marketplace homepage, catalog collection and search."
    status, body = request("/api/products")
    products = json.loads(body)["items"]
    assert status == 200 and products and all(p["status"] == "Published" for p in products)
    assert request("/api/auth/me")[0] == 401
    token = json.loads(request("/api/auth/csrf")[1])["csrf_token"]
    status, body = request(
        "/api/auth/login", {"email": "buyer@demo.local", "password": "DemoOnly-503M!2026"}, token
    )
    assert status == 200 and json.loads(body)["user"]["roles"] == ["Buyer"]
    assert request("/api/auth/me")[0] == 200
    status, body = request("/account")
    assert status == 200 and b'id="password-change"' in body and b'id="phone-start"' in body
    assert b'id="checkout"' not in body
    assert request("/api/openapi.yaml")[0] == 200
    token = json.loads(request("/api/auth/csrf")[1])["csrf_token"]
    assert request("/api/finance/coupons", {}, token)[0] == 403
    status, body = request(
        "/api/checkout",
        {
            "items": [{"product_id": products[0]["id"], "quantity": 1}],
            "shipping_address": "Beirut",
            "test_card_label": "TEST-APPROVE",
            "idempotency_key": "smoke-checkout-key",
        },
        token,
    )
    # 501 while the inventory/gateway modules are missing; once both exist a Paid order
    # (201) or, on a rerun against the same database, its idempotent replay (200).
    result = json.loads(body)
    services = Path(__file__).resolve().parents[1] / "marketplace" / "services"
    if (services / "inventory.py").exists() and (services / "gateway_client.py").exists():
        assert status in {200, 201} and result["order"]["status"] == "Paid", (status, result)
    else:
        assert status == 501 and result["error"]["code"] == "not_implemented", status
    assert request("/api/auth/logout", {}, token)[0] == 204
    assert request("/api/auth/me")[0] == 401
    print(
        "Compose smoke passed: readiness, catalog, CSRF, login, account, policy denial, checkout, logout."
    )


if __name__ == "__main__":
    main()
