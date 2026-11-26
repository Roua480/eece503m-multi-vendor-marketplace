# Implementation status

This repository is a tested STARTER, not the finished coursework application.
OpenAPI describes the complete planned HTTP surface. `x-status: stub` means the
route returns 501 after permission checks; validation/auth failures can occur first.

## Agreed security baseline

The [November 21 threat model v2](threat_model/Marketplace_Threat_Model_v2.pdf)
replaces the earlier shared model. See [SECURITY.md](SECURITY.md) and
[team actions](threat_model/TEAM_ACTIONS.md) before implementing features.
Its November 19 snapshot labels do not change the implementation status below;
real-module evidence remains required. This replacement changes documentation only.

## Working foundation

- Flask factories, separate SQLAlchemy metadata/databases, initial Alembic histories.
- Docker Compose, generated local secrets, readiness probes, migrations and demo seed.
- Session login/logout/current-user/CSRF, suspension checks and session-version checking.
- Central configurable RBAC and P1–P4, deny-overrides, unknown-route denial, audit decisions.
- Published catalog API/search, product detail visibility, small Jinja catalog and login page.
- Audit JSON helper, security headers, CSRF, rate-limit wiring, password hashing.
- Internal charge endpoint with persisted approvals, declines and payload-bound replay.
- Verified marketplace gateway client using the canonical signed gateway protocol.
- Complete planned endpoint specification, owner assignments and internal contracts.
- CI lint/tests/contract checks, PostgreSQL migrations, Compose smoke checks.

## Section 2 independent work completed

Zakaria's policy/audit module now includes the complete independent role/action
matrix, real database-backed route-gate tests, spoofed/stale attribute checks,
per-policy HTTP error-path tests, validated event helpers and PostgreSQL fresh-state
recheck tests. See [AUTHORIZATION_AUDIT.md](AUTHORIZATION_AUDIT.md) for code examples,
test/demo commands and integration handoff. Route tests use test-only sentinels;
they do not implement teammates' handlers or mark their 501 stubs complete.

Remaining Section 2 integration depends on owners adding audit calls after committed
feature operations, filtering owner lists, rechecking locked resources, and running
final feature-level authorization/attack tests as the implementations land.

November 23 Section 2 follow-up: real merged account/product/coupon/checkout/shipping
integration now has dedicated policy/audit evidence. Central hardening rejects
ambiguous YAML mappings, preserves denial audit under malformed context metadata,
sanitizes loader-error text and checks signed session identity/version/expiry on
HTTP `authorize` rechecks. See [current evidence and owner gaps](SECTION2_INTEGRATION.md).
See the account final-denial and Buyer orders entries below for the owner
follow-ups. Mhamad's Finance-create actor recheck remains an integration task.

## Remaining feature work

| Owner | Not implemented in starter |
| --- | --- |
| Joud | Account/Admin APIs, Buyer checkout UI and retry/reload/quote fixes implemented. Word-model hardening adds logout revocation, absolute session age, account-aware throttling, Admin self-suspension protection and injection/tampering tests. Latest-head CI and real payment/coupon integration evidence remain required; see ACCOUNT_SECURITY_REVIEW.md |
| Roua | **Product backend implemented**: own-product list/create/PATCH/publish JSON APIs in `marketplace/product_routes.py`, with strict fields, Draft creation, refreshed user/product locks, central policy rechecks, structured locked-session denial audit and post-commit operation audit (tests: `tests/test_product_api.py`, `tests/test_product_api_postgres.py`). **Seller order backend implemented** in `marketplace/seller_order_routes.py`: own-order list/detail and atomic Paid-to-Shipped with refreshed central rechecks, conditional write and post-commit state audit. Tests: `tests/test_seller_orders.py`, `tests/test_seller_orders_postgres.py`. Seller HTML pages/UI remain stubs/deferred. **Inventory implemented** in `marketplace/services/inventory.py`; caller-owned Session/transaction, sorted row locks, refreshed reads and conditional stock decrement. Direct SQLite/PostgreSQL tests in `tests/test_inventory.py`; checkout integration uses real inventory and coupons. PostgreSQL execution status is recorded in ACCEPTANCE.md |
| Abd Rahman | Checkout uses real inventory, coupons and the verified gateway client. PR #15 durably binds requests before dispatch and audits verified charges whose orders roll back. Abd Rahman owns the checkout transaction and final W4 integration. |
| Mhamad | **Implemented** (`marketplace/services/coupons.py`, `marketplace/coupon_routes.py`): Finance coupon creation and payment list, Buyer coupon preview, and the `quote_coupon`/`redeem_coupon` checkout interfaces with UTC validity, global cap, once-per-Buyer, half-up percentage and capped discounts. Tests: `tests/test_coupons.py`; PostgreSQL races with the real module: `tests/test_coupons_postgres.py` and the coupon cases in `tests/test_checkout_postgres.py`. Real-gateway coupon checkout evidence is in ACCEPTANCE.md. Open: T27 residual decision with Joud |
| Nour | **Buyer orders W3/W5 implemented** on `nour/buyer-orders`. The Buyer page and JSON APIs show owned order history with historical items, totals and tracking. The page also shows the payment outcome implied by the stored order status. Delivery uses fresh actor/order locks, central session/P1/P4 checks, a conditional Shipped-to-Delivered write and a post-commit audit event. PostgreSQL and fixture lifecycle evidence is in [ACCEPTANCE.md](ACCEPTANCE.md#buyer-orders-and-delivery-evidence-nour-w3w5). **W1/W2 implemented** in the separate gateway and verified marketplace client. Real-gateway recovery evidence and residual T40 reconciliation are tracked in ACCEPTANCE.md. |
| Everyone | Feature tests/docs/threat evidence, concurrency/attack suite, final Swagger UI or Postman demo |

`POST /api/checkout` resolves the gateway client through its normal production
path. The gateway commits independently, so a marketplace failure after a charge
can still leave a charge without an order (T40). See [acceptance evidence](ACCEPTANCE.md)
for the real-HTTP cases alongside the existing fake-based regression suite.
Admin first-login restrictions remain enforced; implemented bootstrap replaces both
credentials and revokes older sessions before unlocking operations.
API docs are downloadable and importable into Swagger/Postman; the starter docs page
does not embed Swagger UI. Human approval-free merging is documented; enforcement
depends on repository permissions/settings, not on files alone.

Update this file and each operation's `x-status` when replacing a stub. A feature is
complete only with tests and evidence; never remove a failing test to mark it complete.


## Verified-phone promotion support

Accounts adds a real Twilio Verify adapter and Buyer checkout settings forms. The
optional production profile enforces coupon use once per verified phone across
accounts, preserving Mhamad's coupon locks/caps and Abd Rahman's transaction.
Migration `0003_verified_phone` follows `0002_seed_identity`; affected owners should
review this shared schema/contract change before integrating their next revisions.
No teammate message or independent review has been sent or claimed here.
Delivery is unavailable until real provider credentials are configured locally.
Default demo mode retains per-Buyer eligibility; it does not claim T27 is solved.
Current evidence and remaining limits are recorded in ACCEPTANCE.md.


## November 23 review corrections

Checkout now verifies signed session version and absolute expiry against the fresh
locked Buyer row, and rechecks immediately before gateway dispatch after resource
waits. Invalid sessions deny and audit without payment or checkout persistence.
A service 409 includes `payment_attempted`. The November 23 UI change allowed
a fresh key after a first response reported `false` and kept the key for known
uncertain outcomes. That flag describes the current request. The separate final
review reproduced a concurrent same-key scenario in which a peer dispatched
payment and the UI could start again with a fresh key. Abd Rahman and Joud were
notified. The [review record](ACCEPTANCE.md#separate-final-w1w2-review) tracks
this open checkout/UI issue.

The threat-model PDF preserves its original 31 pages and adds three dated SMS/
checkout pages with data flows, provider trust boundary, phone privacy and SMS-cost
abuse, evidence references and deployment limits. SMS remains unconfigured/inactive
and T27 remains partly mitigated. Subsequent [real-gateway validation](ACCEPTANCE.md#w1w2-on-merged-prs-15-and-16)
verified same-key recovery on PostgreSQL and the Paid, Shipped and Delivered
lifecycle. T40 remains open for cross-database reconciliation. Abd Rahman retains
final W4 validation. The separate W1/W2 review found no implementation blocker
for PR submission. The reported verdict does not constitute risk acceptance
or latest-head CI evidence.


Checkout guard 403/422 rejections now identify the current request as uncharged,
so an item becoming Draft or disappearing after page load permits a fresh corrected
cart. The browser still retains earlier uncertain attempts. See the November 23
follow-up in ACCEPTANCE.md; policy decisions and existing handler transaction
boundaries are unchanged. Final-head checks are linked from the feature PR.


## Account final-denial audit handoff

On feature/account-denial-audit, Joud's account/phone, Admin and logout handlers
use a shared helper to audit an explicit session rejection or delegate the final
decision to central authorization. Denied locked
writes preserve 403/rollback and now include one final correlated deny audit. Tests
cover committed revocation, suspension and expiry across nine operations; real
PostgreSQL lock-wait cases are separate evidence. See SECTION2_INTEGRATION.md and
ACCEPTANCE.md. Finance/gateway/Seller-page work and log retention/access decisions
remain with their existing owners; no new risk acceptance is recorded.
