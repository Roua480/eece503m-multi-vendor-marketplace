# Implementation status

## Current submission status

Both Flask services, independent PostgreSQL databases/migration histories,
Buyer/Seller interfaces and the required account, catalog, checkout, coupon,
payment, order and authorization handlers are implemented. All 51 OpenAPI
operations are marked `implemented`; no feature routes are currently registered
as stubs. This describes implementation availability, not complete risk closure
or passing CI on an eventual submission commit.

Finance actor/session rechecks merged in PR #34. The product-image extension
merged in PR #36, and PR #37 integrated the threat-model corrections. Older
branch-local, starter and integration-pending statements below describe dated
work and are superseded by this summary and the later evidence entries.

Remaining limitations include 100-entry caps on product lists (the Finance payment
list and Buyer/Seller order history are paginated, 100 per page), manual T40 reconciliation,
and the unresolved Section 12B operational decisions, including audit-log access
and retention (T16/T25). Confirm final-head CI and live demo behavior before
submission. See CONTRACTS.md and the threat model for the complete scope.
The [December 1 local validation](SUBMISSION_VALIDATION_2026-12-01.md) records
the Docker/demo checks and their limitations.

## Finance revocation correction (December 1, 2026)

User-requested follow-up on `codex/secure-product-images`: coupon creation now
locks/reloads the Finance actor and rechecks session and central authorization
inside the write transaction. Rejection is audited before returning 403 without
creating a coupon. See ACCEPTANCE.md for current test evidence. The older
threat-model baseline below predates this correction; its Finance-open labels
are historical. Mhamad retains Finance ownership; this is a repository handoff,
not a claim of external notification or review for this documentation cleanup.
The correction subsequently merged in PR #34; see its linked evidence.


## Optional product image extension (December 1, 2026)

Implemented on `codex/secure-product-images` at the user's request: optional
Seller create/add/replace/remove controls; catalog/checkout/Seller thumbnails;
generic illustration when absent; protected image reads, central P1/P2 writes,
strict real-image decoding/re-encoding, metadata removal, size/pixel/rate/quota
limits and atomic database storage in migration 0006. Existing product JSON
writes, stock, checkout/payment and gateway behavior remain unchanged.
See CONTRACTS.md for the image contract and ACCEPTANCE.md for exact validation
and remaining limits. That archive records local validation before the feature
merged in PR #36; its results do not establish CI on a later submission commit.

The original starter status is historical. The current HTTP surface is
implemented as summarized above. If a future operation is marked `x-status: stub`,
it must return 501 after permission checks; no current operation has that status.

## Agreed security baseline

The [November 21 threat model v2](threat_model/Marketplace_Threat_Model_v2.pdf)
replaces the earlier shared model. See [SECURITY.md](SECURITY.md) and
[team actions](threat_model/TEAM_ACTIONS.md) before implementing features.
The November 30 PDF revision replaces its November 19 snapshot labels with
code/test/coverage/owner rows and a shared tested implementation baseline. See
[the final rerun and revision evidence](ACCEPTANCE.md#november-30-full-main-security-rerun-and-threat-model-revision).
That November 30 documentation revision left Finance's final locked actor/session
recheck open; PR #34 subsequently implemented it. Operational decisions and T40
manual reconciliation remain open. Historical
status notes below retain their original scope; no endpoint `x-status` changes.

## Shared infrastructure and implemented services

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
those policy-only tests alone do not establish feature-handler completion.

At the initial Section 2 handoff, integration depended on owners adding audit calls after committed
feature operations, filtering owner lists, rechecking locked resources, and running
final feature-level authorization/attack tests as the implementations land.

November 23 Section 2 follow-up: real merged account/product/coupon/checkout/shipping
integration now has dedicated policy/audit evidence. Central hardening rejects
ambiguous YAML mappings, preserves denial audit under malformed context metadata,
sanitizes loader-error text and checks signed session identity/version/expiry on
HTTP `authorize` rechecks. See [current evidence and owner gaps](SECTION2_INTEGRATION.md).
See the account final-denial and Buyer orders entries below for the owner
follow-ups. Mhamad's Finance-create actor recheck is implemented in
[PR #34](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/34) (locked actor plus central `authorize`; see the
Coupons and Finance evidence in ACCEPTANCE.md).

## Feature implementation and owner evidence

| Owner | Implementation and validation status |
| --- | --- |
| Joud | Account/Admin/session and Buyer checkout UI merged in PR #12; final locked-denial audit in PR #14; durable-retirement recovery in PR #19; checkout response validation in PR #22. Includes logout revocation, absolute session age, account-aware throttling, Admin self-suspension protection and injection/tampering tests. [Final evidence index](ACCEPTANCE.md#joud-final-accountsession-and-checkout-evidence-november-29-2026) links merged work and later real-module integration results. CI must still be checked on the exact submission commit. |
| Roua | **Product backend implemented**: own-product list/create/PATCH/publish JSON APIs in `marketplace/product_routes.py`, with strict fields, Draft creation, refreshed user/product locks, central policy rechecks, structured locked-session denial audit and post-commit operation audit (tests: `tests/test_product_api.py`, `tests/test_product_api_postgres.py`). **Seller order backend implemented** in `marketplace/seller_order_routes.py`: own-order list/detail and atomic Paid-to-Shipped with refreshed central rechecks, conditional write and post-commit state audit. Tests: `tests/test_seller_orders.py`, `tests/test_seller_orders_postgres.py`. **Seller HTML/UI implemented** in PR #20: `/seller` lists own drafts/published products and supports create/edit/publish; `/seller/orders` shows historical details and tracking with shipping forms. Both reuse the existing JSON mutation handlers and central policy for action hints. Escaping/owner/session tests: `tests/test_seller_pages.py`; browser-controller tests: `tests/seller_ui.test.cjs`. See Seller pages W5 evidence in ACCEPTANCE.md for executed checks and limits. **Inventory implemented** in `marketplace/services/inventory.py`; caller-owned Session/transaction, sorted row locks, refreshed reads and conditional stock decrement. Direct SQLite/PostgreSQL tests in `tests/test_inventory.py`; checkout integration uses real inventory and coupons. PostgreSQL execution status is recorded in ACCEPTANCE.md |
| Abd Rahman | Checkout uses real inventory, coupons and the verified gateway client. PR #15 adds durable request binding and unrecorded-charge audit. PRs #18 and #21 add creator leases, fencing and permanent retirement. PR #19 requires retirement proof for browser key release. Abd Rahman owns the checkout transaction and final W4 integration. |
| Mhamad | **Implemented** (`marketplace/services/coupons.py`, `marketplace/coupon_routes.py`): Finance coupon creation and payment list, Buyer coupon preview, and the `quote_coupon`/`redeem_coupon` checkout interfaces with UTC validity, global cap, once-per-Buyer, half-up percentage and capped discounts. Tests: `tests/test_coupons.py`; PostgreSQL races with the real module: `tests/test_coupons_postgres.py` and the coupon cases in `tests/test_checkout_postgres.py`. Coupon creation rechecks the locked Finance actor through central `authorize` before writing (Section 2 follow-up). Real-gateway coupon checkout evidence is in ACCEPTANCE.md (W4 final verification). T27: Joud chose verified-phone mitigation (PR #12), off by default and partly mitigated |
| Nour | **W3/W5 merged in PR #16** with Buyer order history, details, the orders page and audited delivery confirmation. **W1/W2 merged in PR #17** with persisted signed gateway charges and the verified marketplace client. Both PRs passed CI, and PR #17's merge commit passed main CI. Real gateway payment through Seller shipping and Buyer delivery is verified. Abd Rahman's PR #26 completed W4 and the broader real-gateway Section 2 scenario. T40 reconciliation remains manual. See the [final evidence index](ACCEPTANCE.md#nour-final-submission-evidence). |
| Everyone | Feature tests/docs/threat evidence, concurrency/attack suite, final Swagger UI or Postman demo |

`POST /api/checkout` resolves the gateway client through its normal production
path. The gateway commits independently, so a marketplace failure after a charge
can still leave a charge without an order (T40). See [acceptance evidence](ACCEPTANCE.md)
for the real-HTTP cases alongside the existing fake-based regression suite.
Admin first-login restrictions remain enforced; implemented bootstrap replaces both
credentials and revokes older sessions before unlocking operations.
API docs are downloadable and importable into Swagger/Postman; the application docs page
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

Checkout migration `0004_checkout_attempt_lease` (Abd Rahman) follows `0003_verified_phone`.
It adds two nullable columns, `lease_expires_at` and `retired_at`, to `checkout_attempts`,
which only checkout reads or writes. Any other branch that adds a marketplace migration must
rebase onto it, so that Alembic keeps a single head. Migration `0005_checkout_lease_token`
(Abd Rahman, November 28) follows it and adds the nullable `lease_token` fencing column
(independent review follow-up; see ACCEPTANCE.md).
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
notified. The [review record](ACCEPTANCE.md#separate-final-w1w2-review) describes
the finding at the reviewed head. The [combined verification](ACCEPTANCE.md#w1w2-on-merged-prs-1821)
covers the subsequent lease, fencing and retirement-proof changes.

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

Merged in [PR #14](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/14), Joud's account/phone, Admin and logout handlers
use a shared helper to audit an explicit session rejection or delegate the final
decision to central authorization. Denied locked
writes preserve 403/rollback and now include one final correlated deny audit. Tests
cover committed revocation, suspension and expiry across nine operations; real
PostgreSQL lock-wait cases are separate evidence. See SECTION2_INTEGRATION.md and
ACCEPTANCE.md. Finance/gateway/Seller-page work and log retention/access decisions
remain with their existing owners; no new risk acceptance is recorded.


## Joud checkout recovery safety follow-up (November 27, 2026)

Supersedes the earlier UI key-release descriptions above: every dispatched checkout
keeps its original key and request across failures/reloads, including the first
`payment_attempted=false` response. That flag describes only the current request
and cannot exclude a concurrent peer charge. Local validation before dispatch can
still be corrected. A confirmed order permits an explicit new purchase.
The recovery panel links to My orders and explains operator reconciliation when a
payment cannot complete; an empty order list cannot establish that no charge exists.
The later merged PR #19 adds safe server-backed retirement as described below.
Real-module evidence is linked from the final Joud index below.

T41 is mitigated by the existing Admin self-suspension control; named verification
is recorded in ACCEPTANCE.md. Joud's account/Admin/logout handlers take no product
locks, so the L2 user-then-product lock pattern does not occur in those handlers.
T42 remains with Roua/Abd Rahman; no decision is made on their behalf.
Update (November 28): T42 is mitigated, not accepted. Abd Rahman's checkout rejects
suspended Sellers' products on a locked, fresh Seller row (see ACCEPTANCE.md "T42
checkout protection"); Roua hides them from the catalog, search and product pages.


## PR #19 review correction: invalid checkout input (November 27, 2026)

Supersedes the earlier statement that every rejection must permanently retain its
key. This branch integrates Abd Rahman's `8136c69` creator lease/retirement change
from `Abd-Rahman/checkout-attempt-lease`, preserving its migration
`0004_checkout_attempt_lease`. No parallel retirement endpoint/state migration is
introduced. The service/route now supply an explicit `checkout_retired: true` proof
only after durable retirement. The Buyer UI then releases the local attempt and
lets the buyer correct an expired coupon or invalid quantity with a fresh key.
Guard/parser errors, failed retirement, lease expiry and potentially charged
attempts retain recovery; `payment_attempted=false` alone is never sufficient.
Confirmed 409 `checkout_retired` also safely resolves an earlier uncertain attempt.
Actual paid-but-unrecorded attempts that cannot complete still need reconciliation.
Execution evidence and the owner dependency are recorded in ACCEPTANCE.md.


## PR #19 second-review correction: guard-level recovery

The recovery panel now includes Change this checkout. If a product becomes Draft
or unavailable before the first checkout reaches its handler, the Buyer can close
the unused key through `/api/checkout/retire`, independently of product visibility.
The service commits a permanent tombstone before the UI clears recovery. All live,
unknown, potentially charged and completed attempts refuse closure; normal checkout
P3 remains enforced. The new Buyer-only `checkout.retire` action is centrally
configured and rechecked against the locked actor, with CSRF and rate limits.
This reuses PR #18's retirement columns without adding a migration. Contracts,
OpenAPI and dedicated browser/HTTP/PostgreSQL tests cover the insert/charge races
and actor revocation during lock waits; execution results are in ACCEPTANCE.md.


## Souq visual proposal (November 28, 2026)

Uncommitted on `ui/souq-redesign`, based on merged PR #20 (`9e3839f`). Existing HTML
pages share Souq branding, responsive styling, local SVG illustrations and light/dark
themes. This is the user's proposal, not a team-approved name or image decision.
Backend, policy, models, migrations, API contracts and functional controllers are
preserved. See [redesign report](SOUQ_REDESIGN.md) for complete preservation/test
evidence and browser/favicons/photography limits. No publication or merge is claimed.


Souq review corrections: Bootstrap 5.3.8 CSS is now locally bundled through the
existing stylesheet URL, with Souq overrides and real component/grid usage. The
smoke assertion, mobile link names, search punctuation and delivery badge styling
are corrected. Current Python/JavaScript/PostgreSQL, migration and Compose smoke
evidence is in SOUQ_REDESIGN.md. Browser visual acceptance and the favicon-serving
exception remain explicit limitations. All work is still uncommitted on the same
feature branch; neither branding nor imagery is asserted as team-approved.


### Dedicated account settings page

At the user's request, `/account` now hosts Buyer/Seller password changes, optional
phone verification, seller applications and sign-out. `/checkout` retains only
purchase and recovery controls. New read-only `account.page` is centrally configured
for Buyer (Seller retains Buyer), documented in OpenAPI and tested with role/session
and form-relocation coverage. Account APIs and payment recovery behavior are unchanged.
The updated branch remains uncommitted/unpublished; rebuild the stack to use the new URL.


Browser sign-in now lands on the Souq homepage instead of the JSON profile.
Credential-bootstrap-restricted Admins retain their existing profile landing.
JSON login, CSRF, session rotation, rate limits and credential checks are unchanged.


## Joud checkout response validation (November 28, 2026)

The Buyer UI validates the order fields it saves/displays before treating an HTTP
success as completed: lowercase UUID ID, Paid/Failed/Shipped/Delivered status, and
integer total cents within 0–9,000,000,000,000. Invalid responses retain the original
key/request and keep New order unavailable, allowing same-key recovery after reload.
Saved order summaries receive the same checks; damaged storage blocks new payments.
OpenAPI remains implemented; no backend interface or deployment behavior changes.
See ACCEPTANCE.md for T12/T40 browser regression evidence and execution limits.


## Souq local integration after review (November 28, 2026)

Supersedes the earlier uncommitted-state notes: the 47-file redesign was committed
as `c887651`, backed up on `backup/souq-redesign-before-main-20261128`, and main at
`a08612e` was merged into `ui/souq-redesign` as `32d85b4`. Both Souq pages/themes and
PR #21/#22 checkout fencing/response-validation controls are retained. Migration 0005
is applied in the rebuilt local Compose stack. Exact current checks and limitations
are recorded in SOUQ_REDESIGN.md. Nothing has been pushed; branding, visual acceptance,
real-gateway integration, T40/T42 and latest-head CI remain separate requirements.


## Storefront polish (November 28, 2026)

Light-mode page/navbar backgrounds use pure white; dark mode and hero gradients
are unchanged. Customer navigation no longer links to APIs, and customer wording
omits developer instructions. Staff documentation access and payment-simulator
notices remain. The auth illustration tagline has 1rem of top spacing. No API,
policy, model, migration or transaction behavior changes. Validation and separate
AI review are recorded in ACCEPTANCE.md; remote CI must pass before merge.

## Combined gateway and retirement verification

This section records the pre-merge checkpoint. The [final evidence index](ACCEPTANCE.md#nour-final-submission-evidence)
records the subsequent merges, CI and W4 verification.

PRs #18, #19 and #21 preserve the original key when a peer may have charged.
The combined PostgreSQL and real-gateway tests verify safe retirement, bounded
duplicates, failed retirement recovery and the creator being fenced after a
peer charge. Browser regressions verify that the UI releases a dispatched key
only on valid retirement proof. See [combined evidence](ACCEPTANCE.md#w1w2-on-merged-prs-1821).
The [independent review](ACCEPTANCE.md#independent-review-of-the-combined-gateway-and-retirement-flow)
at `a4f84df` confirmed resolution of the original duplicate-charge blocker.
Drain and stop every pre-0005 checkout worker before serving traffic with the
fencing-token implementation, and preserve retirement tombstones. Latest-head
CI, explicit merge approval, final W4 and broader real-client Section 2
verification remain pending. T40 reconciliation remains manual. Joud's merged
PR #22 validates successful and stored checkout orders before enabling a new
purchase. Abd Rahman's merged PR #23 records the required deployment sequence
and clarifies that the five-second wait budget covers attempt resolution.

## W4 final verification (Abd Rahman, November 29, 2026)

Supersedes the "final W4 and broader real-client Section 2 verification remain
pending" notes above. After PR #17, checkout runs with all real modules. Evidence is in
ACCEPTANCE.md "W4 final verification with all real modules":
- Nour's real-gateway PostgreSQL suite;
- a new end-to-end Section 2 scenario through the real gateway;
- a manual browser check;
- the extended live attack checklist (run output in the PR).

The gateway-key conflict message now sends the Buyer to My orders instead of
"Use a new checkout." T40 reconciliation remains manual. T42 checkout merged in PR #29; Roua owns
the separate catalog visibility change documented below.

## Section 2 startup and rate-limit follow-up

The app factory applies early IP budgets to the POST login, checkout,
retirement and coupon preview routes before authorization. Existing view
limits still apply. See [Section 2 submission evidence](SECTION2_INTEGRATION.md#november-29-submission-follow-up).
The startup message and local API examples use http://127.0.0.1:5000.

## Joud final submission handoff (November 29, 2026)

Joud's accounts/Admin/session implementation, final locked-denial audit, Buyer
checkout recovery and response validation are merged in PRs #12, #14, #19 and #22.
The [final evidence index](ACCEPTANCE.md#joud-final-accountsession-and-checkout-evidence-november-29-2026)
links each merged PR, named tests and the later real-gateway W4 evidence. It
supersedes historical Joud integration-pending notes. The contribution row is
current. No endpoint implementation status changes in this documentation handoff.
T40 unmatched-charge reconciliation remains manual; shared log access/retention
decisions remain with the team. Use http://127.0.0.1:5000 for the demo and
Postman or Swagger for Admin/Finance. Recheck affected demo steps and CI on the
exact submission commit after any further merge.


## T42 catalog visibility (Roua, November 29, 2026)

Abd Rahman's checkout protection is merged in PR #29. The separate branch
`codex/roua-t42-catalog`, based on main `b6e5606`, implements current-DB visibility
for HTML/JSON catalog/search, direct product access and checkout selection. The
filter runs before the 100-item cap. P1, Draft rules, own-Seller/Admin exceptions,
account/session checks and publication state are preserved. Reactivation restores
otherwise eligible listings. The merged checkout implementation and its tests are
unchanged. T42 is mitigated, not risk-accepted; this catalog half is tracked in
[PR #31](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/31).
A fresh independent Codex review found no actionable findings; latest-head CI
and merge status are recorded on the PR. See ACCEPTANCE.md and
T42_CATALOG_REVIEW.md for checks and limits.
Real gateway/W4 evidence already exists in PRs #17/#26; a fresh combined browser
rehearsal and CI on the final submission commit remain to be run. T40 unmatched
charges still require same-key recovery or manual reconciliation.

Integration update: main PR #34 now owns the Finance revocation correction. The
combined branch preserves its FOR SHARE actor lock, central recheck and error
rollback; the earlier local NO KEY UPDATE record is historical. Current-head CI
and the PR review record cover integration, with both regression sets retained.


## PR #36 inclusive body-limit correction (December 1)

Waitress now reserves a bounded 64 KiB chunk-framing allowance plus one byte for
its exclusive wire threshold. Flask's inclusive image 3 MiB and JSON 64 KiB
payload caps remain unchanged. Exact-size declared/chunked payloads work; one
extra payload byte is rejected without a write. Excessive chunk framing remains
bounded and can return 413. The private spill threshold exceeds the wire envelope.
Current regression evidence and CI are recorded in PR #36 and ACCEPTANCE.md.
