# Section 2 authorization and audit handoff

Owner: Zakaria. This completes the independent policy/audit implementation and its
tests for the current contracts. It does not implement any teammate's business
handler. No HTTP endpoint, permission grant, database model or migration changes.
Test and independent-review evidence is in [SECTION2_VALIDATION.md](SECTION2_VALIDATION.md).

November 23 update: [merged-feature integration evidence](SECTION2_INTEGRATION.md)
checks the current real handlers against the agreed v2 threat model. Read it for
central recheck hardening, current code/tests and remaining owner-specific gaps.
The November 16 tests below remain gate-only evidence where explicitly labelled.

## What is ready

- Central request guard, configurable RBAC and P1–P4, default deny, deny overrides,
  error denial, public-route enforcement and account restrictions.
- Strict startup configuration validation: lowercase action names, known roles and
  policy IDs, no duplicate entries, exact integer schema version. Configuration is
  copied at startup; changing the source object later does not change live grants.
- Independent expectations for every action against Visitor, Buyer, Seller-column,
  Buyer+Seller, Finance and Admin. Seller-only is a matrix test subject, not a legal
  stored account: real Sellers retain Buyer under the database constraint.
- Actual HTTP routes and database loaders tested against ownership, verification,
  self-purchase, all order states, session/attribute changes and each policy's error path.
- JSON audit schemas and keyword-only typed helpers for required project events.
- PostgreSQL tests showing that a refreshed/locked order or refreshed suspended actor
  changes the permission decision, without the policy module committing transactions.

New route tests replace only the business handler with a **test-only 204 sentinel**,
preserving its actual action metadata, resource loader and global request guard.
They remain valid when teammates implement the handler. A 204 here proves the
authorization gate passed; it does not mean a real shipment/payment/delivery happened.
Product, Seller shipping, account and coupon handlers have since merged. Buyer
orders/delivery remain stubs, and real payment integration remains pending.

## How to use the permission module

Keep `@protected(action, context_loader)` on every route. The global guard evaluates
RBAC before calling the loader. The loader obtains attributes from database objects,
not owner/role/verification/status fields submitted by the browser. Conditional
permissions evaluate all assigned policies until a denial/error; either stops access.
No applicable role grant or unknown action denies.

Do not add conditional ownership checks outside the central policy module. Do filter
list SQL by the current owner; a list action's RBAC grant does not filter rows for you.
Create products as Draft and keep publication in its separate action, as contracted.

For writes, the feature owner reloads/locks resources inside the existing request
transaction, then calls the existing `authorize(user, action, context)` again. Example
integration fragment for Roua's shipping handler (not a handler implemented here):

```python
from flask_login import current_user
from sqlalchemy import select
from marketplace.models import Order, User, db
from marketplace.policy import authorize
from shared.http import error

session = db.session()  # Authentication/context reads have already autobegun it.
actor = session.scalar(
    select(User)
    .where(User.id == current_user.id)
    .with_for_update(read=True)
    .execution_options(populate_existing=True)
)
order = session.scalar(
    select(Order)
    .where(Order.id == order_id)
    .with_for_update()
    .execution_options(populate_existing=True)
)
decision = authorize(actor, "order.ship", {"resource": order})
if not decision.allowed:
    session.rollback()
    return error("forbidden", "This action is not permitted.", 403)
# Owner validates tracking, changes state, and commits or rolls back.
```

Place this fragment inside the feature owner's handler; the return must stop the
handler on denial. Never blindly call `session.begin()` after the request has already
queried the database. Helpers do not refresh or lock for you.

During HTTP requests, `authorize` also binds its non-null actor to the signed
session identity and reuses the account module's `valid_session` check for version
and absolute expiry. Call it after waits on actor/resource locks. A failed session
recheck records `account/session_invalid` and denies. The pure `PolicyEngine` and
app-context/CLI calls retain their existing contract. It never commits or rolls back.
If a handler short-circuits before calling `authorize`, it must audit that denial
itself; see the Joud handoff in the current integration evidence.

Authorization YAML rejects duplicate mapping keys at startup, including repeated
actions, role lists and policy lists. Ambiguous merge overrides are rejected too;
write each rule once. A failed loader returns generic authorization-input text,
without copying exception details. Malformed resource metadata is omitted from
the audit record while preserving its actual decision/policy/reason.

## Audit helper contract

All helpers are in `marketplace.audit`, return `None`, and write one JSON line to the
configured sink. They never mutate models, open a DB transaction, charge a card or
perform permission checks. Permission decisions remain the central policy's job.
Existing login `emit(...)` calls remain compatible. Prefer the helpers for new work.

| Helper | Required inputs | Event |
| --- | --- | --- |
| `authorization_decision` | actor_id (nullable), action, allowed (strict bool), policy, reason; optional resource_type/id/ids | authorization |
| `login_event` | actor_id (nullable on failure), succeeded (strict bool); optional failure reason | login_succeeded / login_failed |
| `admin_operation` | actor_id, action, target_user_id; optional decision/reason | admin_operation |
| `payment_event` | actor_id, order_id, charge_id, status, amount_cents; currency defaults USD | payment |
| `order_state_change` | actor_id, order_id, action, from_state (nullable), to_state | order_state_change |

Envelope: UTC timestamp, event, server-generated request_id (nullable in CLI), plus
event fields. Authorization always includes decision, deciding policy and reason.
Checkout decisions include the IDs of database-loaded products in `resource_ids`;
they never include the submitted address/card/coupon body. A denied RBAC request
does not load the resource, so its resource fields can be null.

Known events enforce required fields. All events enforce the shared field allowlist
and bounded scalar values: IDs/type/policy are ASCII symbols, action names are
lowercase machine codes, reasons are lowercase underscore codes. `resource_ids` is
a list of at most 100 IDs. Amounts are strict nonnegative integer cents within the
contract range, currency is USD, payment status is Approved/Declined, and order
state values are Paid/Failed/Shipped/Delivered. The logger does not decide whether a
state transition or actor is authorized; the central module and feature transaction do.

Invalid log input raises `ValueError` before reaching the sink; errors do not include
the rejected values. Unknown event names remain available for e.g. coupon events,
subject to the common name/field/value checks; only registered events have mandatory
event-specific fields. Do not treat the helper as automatic secret detection. An
arbitrary credential placed in an otherwise valid ID-shaped value cannot be recognized.
Pass only server-selected IDs and fixed machine codes. Never pass request bodies,
passwords, hashes, tokens, signatures, addresses or test-card labels under any field.

## Integration responsibilities retained by each owner

| Owner | Calls to add in their own implementation |
| --- | --- |
| Joud | Keep current login events; optionally adopt `login_event`. After bootstrap/verify/suspend/reactivate commits, call `admin_operation`. Preserve session-version invalidation and request guard. |
| Roua | After committed Paid→Shipped, call `order_state_change`. Use P1/P2 on products and P1/P4 with a locked fresh order for shipping. |
| Abd Rahman | After checkout commit, call `payment_event` and `order_state_change` for verified approval OR decline; leave stock/coupon unchanged on decline. Coordinate the one marketplace transaction. |
| Mhamad | Use central Finance actions and existing audit interface for coupon events. No coupon redemption implementation is supplied by Section 2. |
| Nour | Verify gateway results through the existing protocol; after committed Shipped→Delivered call `order_state_change`. Coordinate payment summaries with Abd Rahman so each event is emitted once. |

Only record successful business state changes **after commit**, not after flush or
before payment verification. Denied authorization is logged automatically before the
handler. Collect stable IDs/codes while preparing the operation; do not pass ORM
objects to logging helpers. A logging failure must not trigger a new payment key or
be mistaken for permission to retry a committed operation. Reliable external log
shipping/crash reconciliation is not provided by this stdout helper.

Example calls, to be placed by owners after their successful commit:

```python
from marketplace.audit import admin_operation, payment_event, order_state_change

admin_operation(actor_id=admin_id, action="admin.verify_seller", target_user_id=seller_id)
payment_event(
    actor_id=buyer_id,
    order_id=order_id,
    charge_id=verified_charge_id,
    status="Approved",
    amount_cents=server_total_cents,
)
order_state_change(
    actor_id=buyer_id, order_id=order_id, action="checkout.create", from_state=None, to_state="Paid"
)
```

## Repeatable Section 2 demo and interview preparation

Use Python 3.12 (the Docker/CI runtime) and the installed development dependencies.

```sh
python -m pytest tests/test_authorization_matrix.py -q
python -m pytest tests/test_authorization_routes.py -q
python -m pytest tests/test_audit.py -q
```

Explain the evidence as follows:

1. Matrix: a Buyer cannot create coupons, Finance cannot ship, and Buyer+Seller can
   buy other sellers' products. Any matching role grants RBAC; a missing grant in
   another role does not veto it.
2. Ownership: `test_buyer_order_detail_uses_database_owner` and
   `test_seller_order_detail_uses_database_owner` use real database orders and direct
   HTTP calls; altered query/body owner IDs cannot change the result.
3. Verification: `test_publish_ignores_forged_verification_and_owner` denies claims
   supplied by the browser. `test_database_verification_changes_apply_to_existing_session`
   shows that an actual database change takes effect without another login.
4. Self-purchase: `test_self_purchase_cannot_be_bypassed_by_claiming_another_seller`
   denies a real Seller buying their own published product.
5. State: shipping/delivery parameterized tests cover Paid, Failed, Shipped, Delivered
   and wrong owners; allowed gates return the test sentinel without changing any row.
6. Errors: `test_each_policy_failure_denies_real_route_and_logs_only_safe_reason`
   deliberately breaks each policy; requests deny and internal exception text is absent.
7. Logs: audit tests show required event fields, UTC/request correlation, no nested
   bodies/free text, exact cents, and safe rejection of invalid logging calls.

For real-stack logs run `python scripts/dev.py`, use the seeded Buyer login described
in README, request `GET /api/finance/payments` and show its 403 and deciding RBAC
entry with `docker compose logs --no-color marketplace`. Published catalog browsing
shows an allowed RBAC entry. No separate log viewer is required.

With dedicated migrated test DB URLs set, run:

```sh
python -m pytest -m postgres -q
```

The new PostgreSQL tests exercise fresh actor/order rechecks across independent
connections. They do not prove checkout/coupon/charge concurrency: those acceptance
tests remain with the feature owners. Final live feature/state-change/logging demos
must be repeated after their implementations land.
