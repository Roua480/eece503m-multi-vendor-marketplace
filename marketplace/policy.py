"""Zakaria's central RBAC + ABAC engine; all marketplace routes pass here."""

from copy import deepcopy
from dataclasses import dataclass
from functools import wraps

import yaml
from flask import current_app, g, has_request_context, request, session
from flask_login import current_user
from werkzeug.exceptions import HTTPException

from marketplace.audit import ACTION, SYMBOL, authorization_decision
from marketplace.services.errors import ValidationError
from shared.http import error

ROLES = {"Visitor", "Buyer", "Seller", "FinanceOfficer", "Admin"}


class _AuthorizationLoader(yaml.SafeLoader):
    """Ambiguous mappings must never silently replace a deny or a policy list."""

    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        keys = set()
        for key_node, _value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                if key in keys:
                    raise ValueError("Ambiguous authorization configuration")
                keys.add(key)
            except TypeError:
                raise ValueError("Invalid authorization configuration") from None
        return super().construct_mapping(node, deep=deep)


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
    if action in {"product.create", "product.update", "product.image_update"}:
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
        if (
            not isinstance(config, dict)
            or type(config.get("version")) is not int
            or config["version"] != 1
        ):
            raise ValueError("Unsupported authorization configuration")
        actions = config.get("actions")
        if not isinstance(actions, dict) or not actions:
            raise ValueError("Authorization actions are required")
        for action, rule in actions.items():
            if not isinstance(action, str) or not ACTION.fullmatch(action):
                raise ValueError("Invalid authorization action name")
            if not isinstance(rule, dict) or set(rule) != {"roles", "policies"}:
                raise ValueError(f"Invalid authorization rule: {action}")
            if (
                not isinstance(rule["roles"], list)
                or not all(isinstance(role, str) for role in rule["roles"])
                or not set(rule["roles"]) <= ROLES
                or len(set(rule["roles"])) != len(rule["roles"])
            ):
                raise ValueError(f"Invalid roles: {action}")
            if (
                not isinstance(rule["policies"], list)
                or not all(isinstance(policy, str) for policy in rule["policies"])
                or not set(rule["policies"]) <= POLICIES.keys()
                or len(set(rule["policies"])) != len(rule["policies"])
            ):
                raise ValueError(f"Invalid policies: {action}")
        self.actions = deepcopy(actions)

    def role_decision(self, user, action):
        if not isinstance(action, str) or not ACTION.fullmatch(action):
            return Decision(False, "RBAC", "unknown_action")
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
        if context is not None and not isinstance(context, dict):
            return Decision(False, "context", "invalid_context")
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
    # Invalid/unknown internal action metadata must deny AND remain auditable.
    # Do not put a rejected action value (possibly free text) into the log.
    action = action if isinstance(action, str) and ACTION.fullmatch(action) else "invalid_action"
    context = context if isinstance(context, dict) else {}
    resource_type, resource_id, product_ids = _audit_context(context)
    authorization_decision(
        actor_id=user.id if user else None,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        resource_ids=product_ids,
        allowed=decision.allowed,
        policy=decision.policy,
        reason=decision.reason,
    )


def _audit_context(context):
    # A failed policy/loader may leave unusable ORM objects. Audit its decision
    # without re-raising that failure or copying unvalidated metadata to the sink.
    try:
        resource = context.get("resource")
        if resource is not None:
            kind, identifier = type(resource).__name__, resource.id
            if all(
                isinstance(value, str) and SYMBOL.fullmatch(value) for value in (kind, identifier)
            ):
                return kind, identifier, None
        else:
            products = context.get("products")
            if isinstance(products, (list, tuple)) and 1 <= len(products) <= 100:
                ids = [product.id for product in products]
                if all(isinstance(value, str) and SYMBOL.fullmatch(value) for value in ids):
                    return "Product", None, sorted(set(ids))
    except Exception:
        pass  # Only metadata is omitted; the original deny/error decision remains.
    return None, None, None


def authorize(user, action, context=None):
    """Use again with locked, freshly loaded resources before sensitive writes."""
    engine = current_app.extensions["policy_engine"]
    decision = engine.role_decision(user, action)
    if decision.allowed and user is not None and has_request_context():
        from marketplace.auth import valid_session

        if session.get("_user_id") != user.id or not valid_session(user):
            decision = Decision(False, "account", "session_invalid")
    if decision.allowed:
        decision = engine.evaluate(user, action, context)
    log_decision(user, action, decision, context)
    return decision


def install_policy(app):
    with open(app.config["AUTHORIZATION_CONFIG"], encoding="utf-8") as stream:
        try:
            config = yaml.load(stream, Loader=_AuthorizationLoader)
        except yaml.YAMLError:
            raise ValueError("Invalid authorization configuration") from None
        app.extensions["policy_engine"] = PolicyEngine(config)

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
        # A rejected checkout never reaches its handler or gateway. This is
        # this request's phase only, not proof about any earlier retry.
        details = {"payment_attempted": False} if action == "checkout.create" else None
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
            except ValidationError:
                log_decision(user, action, Decision(False, "input", "invalid_context"))
                return error(
                    "validation_error", "Invalid authorization input.", 422, details=details
                )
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
            return error(code, "This action is not permitted.", status, details=details)
        return None
