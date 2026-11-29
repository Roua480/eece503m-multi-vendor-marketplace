import json
from unittest.mock import Mock

import pytest

from tests.conftest import csrf, login


@pytest.mark.parametrize("app", [True], indirect=True)
@pytest.mark.parametrize(
    "account,rejection", [(None, 401), ("finance", 403), ("buyer", 422), ("seller", 403)]
)
def test_checkout_rate_limit_counts_guard_rejections(app, client, account, rejection):
    if account:
        login(client, account)
    payload = {"items": []}
    if account == "seller":
        products = client.get("/api/seller/products").json["items"]
        product = next(p for p in products if p["status"] == "Published")
        payload = {"items": [{"product_id": product["id"], "quantity": 1}]}
    headers = csrf(client)
    sink = Mock()
    app.extensions["audit_logger"] = sink
    responses = [client.post("/api/checkout", json=payload, headers=headers) for _ in range(11)]
    assert [r.status_code for r in responses] == [rejection] * 10 + [429]
    decisions = [json.loads(call.args[0]) for call in sink.info.call_args_list]
    assert [row["request_id"] for row in decisions] == [
        r.headers["X-Request-ID"] for r in responses[:10]
    ]
    assert all(row["decision"] == "deny" for row in decisions)
    assert responses[-1].json["error"]["request_id"] == responses[-1].headers["X-Request-ID"]
