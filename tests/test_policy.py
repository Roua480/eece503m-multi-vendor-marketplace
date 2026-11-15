"""Actual policy behavior: role union, ownership, state, errors and configuration."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from marketplace.policy import POLICIES, PolicyEngine


def actor(roles=("Buyer",), **changes):
    return SimpleNamespace(
        id="user-1",
        roles=frozenset(roles),
        seller_verified=False,
        suspended=False,
        must_reset_credentials=False,
        **changes,
    )


def resource(**changes):
    values = {"id": "resource-1", "seller_id": "seller-1", "buyer_id": "user-1", "status": "Paid"}
    values.update(changes)
    return SimpleNamespace(**values)


@pytest.fixture
def config():
    return yaml.safe_load(Path("config/authorization.yaml").read_text(encoding="utf-8"))


@pytest.fixture
def engine(config):
    return PolicyEngine(config)


@pytest.mark.parametrize(
    "action,roles,owner_field",
    [
        ("order.view_buyer", ("Buyer",), "buyer_id"),
        ("order.view_seller", ("Seller", "Buyer"), "seller_id"),
        ("product.update", ("Seller", "Buyer"), "seller_id"),
    ],
)
def test_p1_ownership_allow_deny(engine, action, roles, owner_field):
    user = actor(roles)
    own = resource(**{owner_field: user.id, "status": "Draft"})
    foreign = resource(**{owner_field: "another-user", "status": "Draft"})
    assert engine.evaluate(user, action, {"resource": own}).allowed
    denied = engine.evaluate(user, action, {"resource": foreign})
    assert not denied.allowed and denied.policy == "P1"


def test_p1_published_public_draft_hidden_and_owner_visible(engine):
    assert engine.evaluate(None, "product.view", {"resource": resource(status="Published")}).allowed
    draft = resource(status="Draft")
    assert not engine.evaluate(None, "product.view", {"resource": draft}).allowed
    assert not engine.evaluate(actor(), "product.view", {"resource": draft}).allowed
    assert engine.evaluate(
        actor(("Buyer", "Seller")),
        "product.view",
        {"resource": resource(seller_id="user-1", status="Draft")},
    ).allowed


def test_p2_verified_publish_and_unverified_draft(engine):
    seller = actor(("Buyer", "Seller"))
    own = {"resource": resource(seller_id=seller.id, status="Draft")}
    assert engine.evaluate(seller, "product.create").allowed
    assert not engine.evaluate(seller, "product.publish", own).allowed
    seller.seller_verified = True
    assert engine.evaluate(seller, "product.publish", own).allowed
    seller.seller_verified = False
    assert not engine.evaluate(
        seller, "product.update", {"resource": resource(seller_id=seller.id, status="Published")}
    ).allowed


def test_p3_dual_role_can_buy_other_seller_but_not_self(engine):
    user = actor(("Buyer", "Seller"))
    assert engine.evaluate(
        user, "checkout.create", {"products": [resource(status="Published")]}
    ).allowed
    denial = engine.evaluate(
        user, "checkout.create", {"products": [resource(seller_id=user.id, status="Published")]}
    )
    assert not denial.allowed and denial.policy == "P3"
    assert not engine.evaluate(user, "checkout.create", {"products": []}).allowed
    assert not engine.evaluate(
        user, "checkout.create", {"products": [resource(status="Draft")]}
    ).allowed


@pytest.mark.parametrize(
    "action,roles,good,bad,owner",
    [
        ("order.ship", ("Buyer", "Seller"), "Paid", "Failed", "seller_id"),
        ("order.deliver", ("Buyer",), "Shipped", "Paid", "buyer_id"),
    ],
)
def test_p4_state_allow_deny_and_repeated_transition(engine, action, roles, good, bad, owner):
    user = actor(roles)
    assert engine.evaluate(
        user, action, {"resource": resource(**{owner: user.id, "status": good})}
    ).allowed
    assert not engine.evaluate(
        user, action, {"resource": resource(**{owner: user.id, "status": bad})}
    ).allowed
    repeated = "Shipped" if action == "order.ship" else "Delivered"
    assert not engine.evaluate(
        user, action, {"resource": resource(**{owner: user.id, "status": repeated})}
    ).allowed


def test_rbac_short_circuits_before_abac(engine, monkeypatch):
    def explode(*args):
        pytest.fail("ABAC must not run after RBAC denied")

    monkeypatch.setitem(POLICIES, "P1", explode)
    decision = engine.evaluate(actor(("FinanceOfficer",)), "product.update")
    assert not decision.allowed and decision.policy == "RBAC"


def test_policy_error_fails_closed(engine, monkeypatch):
    def broken(*args):
        raise RuntimeError("database unavailable")

    monkeypatch.setitem(POLICIES, "P1", broken)
    decision = engine.evaluate(actor(), "order.view_buyer", {"resource": resource()})
    assert not decision.allowed and decision.reason == "policy_error"


def test_deny_overrides_a_permit(engine):
    # P1 permits own order; P4 still denies invalid transition.
    decision = engine.evaluate(actor(), "order.deliver", {"resource": resource(status="Failed")})
    assert not decision.allowed and decision.policy == "P4"


def test_unknown_action_and_empty_grant_deny(config):
    config["actions"]["nobody.action"] = {"roles": [], "policies": []}
    engine = PolicyEngine(config)
    assert not engine.evaluate(actor(), "missing").allowed
    assert not engine.evaluate(actor(), "nobody.action").allowed
    assert not bool(engine.evaluate(actor(), "missing"))
    assert bool(engine.evaluate(actor(), "catalog.browse"))


def test_configuration_changes_grants_and_policy_assignments(config):
    modified = deepcopy(config)
    modified["actions"]["order.deliver"]["policies"] = ["P1"]
    modified["actions"]["payment.list"]["roles"] = ["Buyer"]
    engine = PolicyEngine(modified)
    assert engine.evaluate(actor(), "order.deliver", {"resource": resource(status="Paid")}).allowed
    assert engine.evaluate(actor(), "payment.list").allowed
    assert not PolicyEngine(config).evaluate(actor(), "payment.list").allowed


def test_staff_separation_and_reset_gate(engine):
    admin = actor(("Admin",))
    assert not engine.evaluate(admin, "coupon.create").allowed
    assert not engine.evaluate(admin, "payment.list").allowed
    admin.must_reset_credentials = True
    assert not engine.evaluate(admin, "admin.verify_seller").allowed
    assert engine.evaluate(admin, "admin.bootstrap").allowed
    assert engine.evaluate(admin, "auth.logout").allowed


def test_suspended_user_denied_even_with_matching_role(engine):
    user = actor()
    user.suspended = True
    assert not engine.evaluate(user, "order.list_buyer").allowed


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"version": 2},
        {"version": 1, "actions": {}},
        {"version": 1, "actions": {"x": {"roles": ["God"], "policies": []}}},
        {"version": 1, "actions": {"x": {"roles": ["Buyer"], "policies": ["P99"]}}},
    ],
)
def test_invalid_policy_configuration_rejected(bad):
    with pytest.raises(ValueError):
        PolicyEngine(bad)
