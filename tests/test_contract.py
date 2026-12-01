import re
from pathlib import Path

import yaml
from openapi_spec_validator import validate

from gateway import create_app as gateway_factory
from marketplace.routes import FEATURE_ROUTES
from tests.conftest import login


def specification():
    return yaml.safe_load(Path("docs/openapi.yaml").read_text(encoding="utf-8"))


def test_complete_openapi_is_valid():
    validate(specification())


def test_every_marketplace_route_has_contract_and_policy(app):
    spec = specification()
    engine = app.extensions["policy_engine"]
    actual = set()
    for rule in app.url_map.iter_rules():
        path = re.sub(r"<(\w+)>", r"{\1}", rule.rule)
        view = app.view_functions[rule.endpoint]
        assert hasattr(view, "policy_action"), rule.rule
        assert view.policy_action in engine.actions
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            actual.add((path, method.lower()))
            operation = spec["paths"][path][method.lower()]
            assert operation["x-action"] == view.policy_action
            assert operation["x-owner"]
    planned = {
        (path, method)
        for path, methods in spec["paths"].items()
        for method, op in methods.items()
        if op["x-service"] != "gateway"
    }
    assert actual == planned


def test_every_stub_has_named_owner_and_honest_contract_status():
    spec = specification()
    for method, path, _action, owner, _context in FEATURE_ROUTES:
        path = re.sub(r"<(\w+)>", r"{\1}", path)
        operation = spec["paths"][path][method.lower()]
        assert operation["x-status"] == "stub"
        assert operation["x-owner"] == owner
        assert "501" in operation["responses"]


def test_buyer_orders_contract_marks_all_four_handlers_implemented():
    paths = specification()["paths"]
    operations = [
        paths["/orders"]["get"],
        paths["/api/buyer/orders"]["get"],
        paths["/api/buyer/orders/{order_id}"]["get"],
        paths["/api/buyer/orders/{order_id}/deliver"]["post"],
    ]
    for operation in operations:
        assert operation["x-status"] == "implemented"
        assert "501" not in operation["responses"]
    assert operations[-1]["security"] == [{"cookieAuth": [], "csrfToken": []}]


def test_gateway_contract_matches_its_routes():
    app = gateway_factory(
        {
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "GATEWAY_API_TOKEN": "token-" * 10,
            "PAYMENT_SIGNING_KEY": "signing-" * 10,
        }
    )
    spec = specification()
    actual = {
        (rule.rule, method.lower())
        for rule in app.url_map.iter_rules()
        for method in rule.methods - {"HEAD", "OPTIONS"}
    }
    planned = {
        (path, method)
        for path, methods in spec["paths"].items()
        for method, op in methods.items()
        if op["x-service"] in {"gateway", "both"}
    }
    assert actual == planned


def test_declared_actions_are_all_used(app):
    used = {getattr(view, "policy_action", None) for view in app.view_functions.values()}
    assert set(app.extensions["policy_engine"].actions) == used


def test_every_operation_is_documented_for_readers():
    """Swagger and Postman show the summary, description and tag of each operation."""
    for path, methods in specification()["paths"].items():
        for method, operation in methods.items():
            where = f"{method.upper()} {path}"
            assert len(operation["summary"]) >= 8, where
            assert len(operation["description"]) >= 40, where
            assert "See shared business rules" not in operation["description"], where
            assert operation["tags"] == [operation["x-owner"]], where


def test_phone_status_matches_its_documented_response(client):
    login(client)
    response = client.get("/api/auth/phone")
    documented = specification()["paths"]["/api/auth/phone"]["get"]["responses"]["200"]
    schema = documented["content"]["application/json"]["schema"]
    assert response.status_code == 200
    assert set(response.json) == set(schema["required"]) == set(schema["properties"])
