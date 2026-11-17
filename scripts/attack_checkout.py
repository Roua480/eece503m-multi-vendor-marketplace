"""Live checkout attack demo (Abd Rahman). Standard library only.

Run against the Compose stack AFTER the inventory and gateway modules are merged:
    python scripts/attack_checkout.py
Each case prints PASS when the system rejects the attack the way the threat model says.
Some cases consume demo stock/coupons; use a fresh stack between full runs. Checkout is
limited to 10/min per IP, so the script waits for a new window when it hits 429 (~2 min).
"""

import http.cookiejar
import json
import threading
import time
import urllib.error
import urllib.request
import uuid

BASE = "http://localhost:5000"
PASSWORD = "DemoOnly-503M!2026"
RESULTS = []


class Session:
    def __init__(self, account):
        jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        status, body = self.call("/api/auth/login", {"email": account, "password": PASSWORD})
        assert status == 200, f"login failed for {account}: {status} {body}"

    def call(self, path, payload=None):
        headers, data = {}, None
        if payload is not None:
            token = self._json("/api/auth/csrf")[1]["csrf_token"]
            headers = {"Content-Type": "application/json", "X-CSRFToken": token}
            data = json.dumps(payload).encode()
        return self._json(path, data, headers)

    def _json(self, path, data=None, headers=None):
        request = urllib.request.Request(BASE + path, data=data, headers=headers or {})
        try:
            with self.opener.open(request, timeout=30) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"null")


def check(name, ok, detail=""):
    RESULTS.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def checkout(session, payload):
    status, result = session.call("/api/checkout", payload)
    if status == 429:
        print("       (rate limit reached as designed; waiting 61 s for a new window)")
        time.sleep(61)
        status, result = session.call("/api/checkout", payload)
    return status, result


def body(product_id, quantity=1, **extra):
    return {
        "items": [{"product_id": product_id, "quantity": quantity}],
        "shipping_address": "Demo Street, Beirut",
        "test_card_label": "TEST-APPROVE",
        "idempotency_key": f"demo-{uuid.uuid4()}",
        **extra,
    }


def product(session, name):
    items = session.call("/api/products")[1]["items"]
    return next(p for p in items if p["name"] == name)


def main():
    buyer = Session("buyer@demo.local")
    notebook = product(buyer, "Demo Notebook")
    status, probe = checkout(buyer, body(notebook["id"], test_card_label="TEST-DECLINE"))
    if status == 501:
        print("Checkout dependencies are not merged yet (501). Nothing to attack.")
        return
    check("Declined card -> Failed order", status == 201 and probe["order"]["status"] == "Failed")
    check("Decline leaves stock", product(buyer, "Demo Notebook")["stock"] == notebook["stock"])

    for label, payload in [
        ("Client total_cents", body(notebook["id"], total_cents=1)),
        ("Client status Paid", body(notebook["id"], status="Paid")),
        ("Negative quantity", body(notebook["id"], -1)),
        ("Fractional quantity", body(notebook["id"], 1.5)),
        ("Boolean quantity", body(notebook["id"], True)),
        ("Lower-case card label", body(notebook["id"], test_card_label="test-approve")),
    ]:
        status, _ = checkout(buyer, payload)
        check(f"Tampering: {label}", status == 422, f"-> {status}")

    seller = Session("seller@demo.local")
    status, _ = checkout(seller, body(notebook["id"]))
    check("Self-purchase by Buyer+Seller (P3)", status == 403, f"-> {status}")

    payload = body(notebook["id"], coupon_code="FIXED500")
    first, created = checkout(buyer, payload)
    again, replay = checkout(buyer, payload)
    same = first in {200, 201} and again == 200 and replay["order"]["id"] == created["order"]["id"]
    check("Retry same key -> same order, no new charge", same, f"-> {first}/{again}")
    if first == 201:
        check("Server-side discount", created["order"]["total_cents"] == 2000 - 500)
    status, _ = checkout(buyer, {**payload, "shipping_address": "Elsewhere"})
    check("Same key, different payload -> 409", status == 409, f"-> {status}")
    status, _ = checkout(buyer, body(notebook["id"], coupon_code="FIXED500"))
    check("Coupon reuse by same buyer -> 409", status == 409, f"-> {status}")
    status, _ = checkout(buyer, body(notebook["id"], coupon_code="EXPIRED10"))
    check("Expired coupon -> 422", status == 422, f"-> {status}")

    last = product(buyer, "Last Unit")
    if last["stock"] != 1:
        print("[SKIP] Last-unit race: re-seed a fresh stack so 'Last Unit' has stock 1.")
    else:
        print("       (waiting 61 s so the race starts in a fresh rate-limit window)")
        time.sleep(61)
        racers = [buyer, Session("unverified@demo.local")]
        barrier, statuses = threading.Barrier(2), []

        def race(session):
            barrier.wait()
            statuses.append(session.call("/api/checkout", body(last["id"]))[0])

        threads = [threading.Thread(target=race, args=(s,)) for s in racers]
        [t.start() for t in threads]
        [t.join() for t in threads]
        check("Last-unit race -> one 201, one 409", sorted(statuses) == [201, 409], str(statuses))
        check("Stock never negative", product(buyer, "Last Unit")["stock"] == 0)

    limited = [buyer.call("/api/checkout", {"items": []})[0] for _ in range(11)]
    check("Checkout rate limit 10/min", 429 in limited, str(limited))
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} checks passed. Show `docker compose logs marketplace`.")


if __name__ == "__main__":
    main()
