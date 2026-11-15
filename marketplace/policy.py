"""Zakaria's central RBAC + ABAC engine; all marketplace routes pass here."""

from dataclasses import dataclass
from functools import wraps

import yaml
from flask import current_app, g, request
from flask_login import current_user
from werkzeug.exceptions import HTTPException

from marketplace.audit import emit
from marketplace.services.errors import ValidationError
from shared.http import error

ROLES = {"Visitor", "Buyer", "Seller", "FinanceOfficer", "Admin"}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    policy: str
    reason: str

    def __bool__(self):
        return self.allowed


def ownership(user, action, context):
    resource = context.get("resource")
    if resource is None:
        return False
    if action == "product.view" and resource.status == "Published":
        return True
    if user is None:
        return False
    if action.startswith("product.") or action in {"order.view_seller", "order.ship"}:
        return "Seller" in user.roles and resource.seller_id == user.id
    if action in {"order.view_buyer", "order.deliver"}:
        return "Buyer" in user.roles and resource.buyer_id == user.id
    return False


def verification(user, action, context):
    if user is None or "Seller" not in user.roles:
        return False
    # Creation is draft-only; general updates cannot change status.
    if action in {"product.create", "product.update"}:
        resource = context.get("resource")
        return action == "product.create" or resource.status == "Draft" or user.seller_verified
    return action == "product.publish" and user.seller_verified


def no_self_purchase(user, action, context):
    products = context.get("products", ())
    return bool(user is not None and products) and all(
        product.seller_id != user.id and product.status == "Published" for product in products
    )


def order_state(user, action, context):
    resource = context.get("resource")
    required = {"order.ship": "Paid", "order.deliver": "Shipped"}.get(action)
    return required is not None and resource is not None and resource.status == required


POLICIES = {"P1": ownership, "P2": verification, "P3": no_self_purchase, "P4": order_state}


class PolicyEngine:
    def __init__(self, config):
        if not isinstance(config, dict) or config.get("version") != 1:
            raise ValueError("Unsupported authorization configuration")
        actions = config.get("actions")
        if not isinstance(actions, dict) or not actions:
            raise ValueError("Authorization actions are required")
        for action, rule in actions.items():
            if not isinstance(rule, dict) or set(rule) != {"roles", "policies"}:
                raise ValueError(f"Invalid authorization rule: {action}")
            if not isinstance(rule["roles"], list) or not set(rule["roles"]) <= ROLES:
                raise ValueError(f"Invalid roles: {action}")
            if (
                not isinstance(rule["policies"], list)
                or not set(rule["policies"]) <= POLICIES.keys()
            ):
                raise ValueError(f"Invalid policies: {action}")
        self.actions = actions

    def role_decision(self, user, action):
        rule = self.actions.get(action)
        if not rule:
            return Decision(False, "RBAC", "unknown_action")
        if user is not None and user.suspended:
            return Decision(False, "account", "suspended")
        roles = user.roles if user is not None else {"Visitor"}
        if not roles.intersection(rule["roles"]):
            return Decision(False, "RBAC", "role_not_permitted")
        if (
            user is not None
            and user.must_reset_credentials
            and action
            not in {
                "admin.bootstrap",
                "auth.logout",
                "auth.csrf",
                "auth.me",
                "auth.password",
            }
        ):
            return Decision(False, "account", "credential_reset_required")
        return Decision(True, "RBAC", "role_permitted")

    def evaluate(self, user, action, context=None):
        preliminary = self.role_decision(user, action)
        if not preliminary.allowed:
            return preliminary
        assigned = self.actions[action]["policies"]
        permitted = []
        for name in assigned:
            try:
                result = POLICIES[name](user, action, context or {})
                if result is not True:
                    return Decision(False, name, "policy_denied")
            except Exception:
                return Decision(False, name, "policy_error")
            permitted.append(name)
        return Decision(True, "+".join(permitted) or "RBAC", "permitted")


def protected(action, context=None):
    """Attach metadata; the global before_request guard enforces it."""

    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            return function(*args, **kwargs)

        wrapped.policy_action = action
        wrapped.policy_context = context
        return wrapped

    return decorate


def log_decision(user, action, decision, context=None):
    resource = (context or {}).get("resource")
    emit(
        "authorization",
        actor_id=user.id if user else None,
        action=action,
        resource_type=type(resource).__name__ if resource else None,
        resource_id=getattr(resource, "id", None),
        decision="allow" if decision.allowed else "deny",
        policy=decision.policy,
        reason=decision.reason,
    )


def authorize(user, action, context=None):
    """Use again with locked, freshly loaded resources before sensitive writes."""
    decision = current_app.extensions["policy_engine"].evaluate(user, action, context)
    log_decision(user, action, decision, context)
    return decision


def install_policy(app):
    with open(app.config["AUTHORIZATION_CONFIG"], encoding="utf-8") as stream:
        app.extensions["policy_engine"] = PolicyEngine(yaml.safe_load(stream))

    @app.before_request
    def enforce_policy():
        user = current_user._get_current_object() if current_user.is_authenticated else None
        view = app.view_functions.get(request.endpoint)
        if view is None:
            log_decision(user, "unmapped_route", Decision(False, "RBAC", "route_not_found"))
            return None  # Preserve Flask's 404/405 without invoking a feature.
        action = getattr(view, "policy_action", None)
        if action is None:
            log_decision(user, "unmapped_route", Decision(False, "RBAC", "unprotected_route"))
            return error("forbidden", "This route has no authorization rule.", 403)
        engine = app.extensions["policy_engine"]
        decision = engine.role_decision(user, action)
        context = {}
        if decision.allowed:
            try:
                loader = getattr(view, "policy_context", None)
                context = loader(**request.view_args) if loader else {}
                g.policy_context = context
                decision = engine.evaluate(user, action, context)
            except HTTPException:
                log_decision(user, action, Decision(False, "input", "invalid_request"))
                raise  # Preserve safe 400/413/415 handlers; never run the feature.
            except ValidationError as exc:
                log_decision(user, action, Decision(False, "input", "invalid_context"))
                return error("validation_error", str(exc), 422)
            except Exception:
                # Unexpected database/load/policy failures deny. No feature runs.
                decision = Decision(False, "context", "context_unavailable")
        log_decision(user, action, decision, context)
        if not decision.allowed:
            status = 403 if user else 401
            # Hidden drafts/resources must not leak their existence to anonymous callers.
            if action == "product.view":
                return error("not_found", "Resource not found.", 404)
            code = (
                "credential_reset_required"
                if decision.reason == "credential_reset_required"
                else "forbidden"
            )
            return error(code, "This action is not permitted.", status)
        return None
