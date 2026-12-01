"""Independent expectations from the brief/contracts, not generated from runtime grants."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from marketplace.policy import POLICIES, PolicyEngine

ALL = {"Visitor", "Buyer", "Seller", "FinanceOfficer", "Admin"}
MEMBERS = ALL - {"Visitor"}
EXPECTED = {
    "catalog.browse": ALL,
    "product.view": ALL,
    "auth.csrf": ALL,
    "auth.register": {"Visitor"},
    "auth.login": {"Visitor"},
    "auth.logout": MEMBERS,
    "auth.me": MEMBERS,
    "auth.password": MEMBERS,
    "auth.phone": {"Buyer"},
    "seller.apply": {"Buyer"},
    "product.list_own": {"Seller"},
    "product.create": {"Seller"},
    "product.update": {"Seller"},
    "product.image_update": {"Seller"},
    "product.publish": {"Seller"},
    "checkout.create": {"Buyer"},
    "checkout.page": {"Buyer"},
    "account.page": {"Buyer"},
    "checkout.retire": {"Buyer"},
    "coupon.preview": {"Buyer"},
    "order.list_buyer": {"Buyer"},
    "order.view_buyer": {"Buyer"},
    "order.deliver": {"Buyer"},
    "order.list_seller": {"Seller"},
    "order.view_seller": {"Seller"},
    "order.ship": {"Seller"},
    "coupon.create": {"FinanceOfficer"},
    "payment.list": {"FinanceOfficer"},
    "admin.bootstrap": {"Admin"},
    "admin.verify_seller": {"Admin"},
    "admin.suspend": {"Admin"},
    "admin.reactivate": {"Admin"},
    "docs.view": MEMBERS,
    "system.health": ALL,
}
CONDITIONAL = {
    "product.image_update": ["P1", "P2"],
    "product.view": ["P1"],
    "product.create": ["P2"],
    "product.update": ["P1", "P2"],
    "product.publish": ["P1", "P2"],
    "checkout.create": ["P3"],
    "coupon.preview": ["P3"],
    "order.view_buyer": ["P1"],
    "order.deliver": ["P1", "P4"],
    "order.view_seller": ["P1"],
    "order.ship": ["P1", "P4"],
}
SUBJECTS = [None, {"Buyer"}, {"Seller"}, {"Buyer", "Seller"}, {"FinanceOfficer"}, {"Admin"}]


@pytest.fixture(scope="module")
def engine():
    return PolicyEngine(yaml.safe_load(Path("config/authorization.yaml").read_text()))


@pytest.mark.parametrize("action", sorted(EXPECTED))
@pytest.mark.parametrize(
    "roles", SUBJECTS, ids=["visitor", "buyer", "seller-column", "buyer-seller", "finance", "admin"]
)
def test_all_role_action_grants_match_independent_matrix(engine, action, roles):
    user = (
        None
        if roles is None
        else SimpleNamespace(roles=frozenset(roles), suspended=False, must_reset_credentials=False)
    )
    actual_roles = {"Visitor"} if roles is None else roles
    assert engine.role_decision(user, action).allowed == bool(actual_roles & EXPECTED[action])


def test_all_actions_and_conditional_assignments_are_accounted_for(engine):
    assert set(engine.actions) == EXPECTED.keys()
    for action, rule in engine.actions.items():
        assert rule["policies"] == CONDITIONAL.get(action, [])


@pytest.mark.parametrize("policy", ["P1", "P2", "P3", "P4"])
@pytest.mark.parametrize("behavior", ["error", "none", "truthy_integer"])
def test_each_policy_error_or_nonboolean_result_denies(engine, monkeypatch, policy, behavior):
    config = {"version": 1, "actions": {"test.action": {"roles": ["Buyer"], "policies": [policy]}}}

    def result(*args):
        if behavior == "error":
            raise RuntimeError("not exposed to the client")
        return 1 if behavior == "truthy_integer" else None

    monkeypatch.setitem(POLICIES, policy, result)
    user = SimpleNamespace(roles={"Buyer"}, suspended=False, must_reset_credentials=False)
    decision = PolicyEngine(config).evaluate(user, "test.action", {})
    assert not decision and decision.policy == policy
    assert decision.reason == ("policy_error" if behavior == "error" else "policy_denied")


@pytest.mark.parametrize("order", [["P1", "P4"], ["P4", "P1"]])
def test_deny_overrides_regardless_of_assignment_order(monkeypatch, order):
    monkeypatch.setitem(POLICIES, "P1", lambda *args: False)
    monkeypatch.setitem(POLICIES, "P4", lambda *args: True)
    engine = PolicyEngine(
        {"version": 1, "actions": {"test.action": {"roles": ["Buyer"], "policies": order}}}
    )
    user = SimpleNamespace(roles={"Buyer"}, suspended=False, must_reset_credentials=False)
    assert engine.evaluate(user, "test.action").policy == "P1"


@pytest.mark.parametrize(
    "bad",
    [
        {"version": True, "actions": {"test.action": {"roles": [], "policies": []}}},
        {"version": 1, "actions": {None: {"roles": [], "policies": []}}},
        {"version": 1, "actions": {"": {"roles": [], "policies": []}}},
        {"version": 1, "actions": {"test.Action": {"roles": ["Visitor"], "policies": []}}},
        {"version": 1, "actions": {"test.action": {"roles": [{}], "policies": []}}},
        {"version": 1, "actions": {"test.action": {"roles": ["Buyer", "Buyer"], "policies": []}}},
        {"version": 1, "actions": {"test.action": {"roles": ["Buyer"], "policies": [{}]}}},
        {"version": 1, "actions": {"test.action": {"roles": ["Buyer"], "policies": ["P1", "P1"]}}},
    ],
)
def test_malformed_configuration_is_rejected_without_partial_startup(bad):
    with pytest.raises(ValueError):
        PolicyEngine(bad)


def test_configuration_input_is_copied_at_startup():
    config = {"version": 1, "actions": {"test.action": {"roles": [], "policies": []}}}
    engine = PolicyEngine(config)
    config["actions"]["test.action"]["roles"].append("Visitor")
    assert not engine.evaluate(None, "test.action")
    assert PolicyEngine(deepcopy(config)).evaluate(None, "test.action")


@pytest.mark.parametrize("context", [[], "forged-context", True, 1])
def test_malformed_context_denies_even_for_role_only_actions(engine, context):
    decision = engine.evaluate(None, "catalog.browse", context)
    assert not decision and decision.reason == "invalid_context"


@pytest.mark.parametrize("action", [None, [], {}, True, "bad.Action", "PRIVATE KEY IN ACTION"])
def test_malformed_action_cannot_raise_or_grant_permission(engine, action):
    decision = engine.evaluate(None, action)
    assert not decision and decision.reason == "unknown_action"
