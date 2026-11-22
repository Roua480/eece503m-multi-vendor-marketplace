# Acceptance backlog

`Foundation` checks run now. `Feature` checks are required before final submission
and are deliberately not represented by skipped or fake passing tests.

| ID | Stage | Check | Owner |
| --- | --- | --- | --- |
| A01 | Foundation | Clean startup, separate DBs, migrations and repeatable seed | Zakaria |
| A02 | Foundation | All actual routes have policy metadata and OpenAPI entries | Zakaria |
| A03 | Foundation | P1–P4 allow/deny, RBAC short-circuit, dual role, fail closed, configurable assignments | Zakaria |
| A04 | Foundation | Login, bad credentials, CSRF, session-version revocation, suspension | Joud/Zakaria |
| A05 | Foundation | Draft hidden from public, owner can see, published search works | Roua/Zakaria |
| A06 | Foundation | Signature tampering, wrong amount/currency/key/hash/status rejected | Nour/Zakaria |
| A07 | Feature | Register only Buyer, seller application keeps Buyer, staff separation | Joud |
| A08 | Feature | Admin must replace BOTH defaults; suspension kills existing sessions immediately | Joud |
| A09 | Feature | Seller draft/edit/publish and own-order access; cross-owner calls denied | Roua; product JSON APIs implemented/tested in `tests/test_product_api.py` and `tests/test_product_api_postgres.py`; Seller pages and order handlers still pending |
| A10 | Feature | Server totals, strict quantities, single seller, unknown fields rejected | Abd Rahman; tests/test_checkout.py, tests/test_checkout_money_and_input.py |
| A11 | Feature | Approval Paid; decline Failed with unchanged stock/coupon; invalid signature never Paid | Abd Rahman/Nour; coordinator side in tests/test_checkout.py (real gateway Pending) |
| A12 | Feature | Percentage half-up rounding, fixed cap, UTC boundaries, expiry, global cap, once per buyer | Mhamad; tests/test_coupons.py (`test_validity_window_is_inclusive_start_exclusive_end_in_utc` with fixed clocks, `test_percentage_discount_rounds_half_up_to_the_cent`, `test_fixed_discount_is_capped_at_the_subtotal`, `test_global_cap_and_once_per_buyer_are_checked_in_the_quote`, `test_preview_matches_checkout_to_the_cent`) |
| A13 | Feature | Same checkout retry yields same order/charge; different payload same key gives 409 | Abd Rahman/Nour; tests/test_checkout.py, tests/test_checkout_postgres.py (real gateway Pending) |
| A14 | Feature | Concurrent PostgreSQL last-unit checkouts: at most one Paid, stock never negative | Roua/Abd Rahman; tests/test_checkout_postgres.py with real inventory/coupons and fake gateway; direct service races in tests/test_inventory.py; execution evidence below |
| A15 | Feature | Concurrent PostgreSQL last coupon use and same-buyer use: no over-redemption | Mhamad/Abd Rahman; REAL coupon/inventory modules (gateway still fake): two-buyer last-use and one-buyer two-key races in tests/test_checkout_postgres.py; eight-way cap and same-code races, preview-never-reserves and Finance duplicate-code races in tests/test_coupons_postgres.py. Final rerun with Nour's gateway pending |
| A16 | Feature | Concurrent gateway identical key creates one charge; altered payload gives 409 | Nour |
| A17 | Feature | Paid→Shipped→Delivered only; wrong owner, skipped/repeated actions denied | Roua/Nour |
| A18 | Feature | Buyer/Seller web flows work; Admin/Finance API-only demo works | All |
| A19 | Feature | Login/preview/checkout rate limits and audit events demonstrated | All |
| A20 | Feature | Every threat mapped to implementation + real test/demo evidence | All |
| A21 | Feature | All planned routes implemented; no remaining 501/stub statuses | All |
| A22 | Section 2 | Full independent role/action matrix and per-policy error/nonboolean denial | Zakaria; tests/test_authorization_matrix.py |
| A23 | Section 2 | Actual route/database authorization gates, spoofed/stale attributes, all order states; no business handler execution | Zakaria; tests/test_authorization_routes.py |
| A24 | Section 2 | Required audit schemas/helpers, value bounds, sensitive-payload rejection and caller compatibility | Zakaria; tests/test_audit.py |
| A25 | Section 2 | PostgreSQL refreshed/locked state and actor rechecks; policy does not commit | Zakaria; tests/test_authorization_postgres.py |

For concurrency tests use independent PostgreSQL connections and a synchronization
barrier, then assert committed rows/counters and gateway charge counts. A serial test
or SQLite test is not concurrency evidence. Use fixed clocks for coupon boundary tests.

## Threat model v2 evidence

Use the agreed [PDF](threat_model/Marketplace_Threat_Model_v2.pdf), sections 8-12,
as the security baseline for A20. T01-T27 retain their meanings; T40-T42 are added.
The old shared register is superseded. The PDF's historical evidence labels are
not new test results, and section 12C recommendations remain optional.

For each feature PR, append actual evidence here: PDF threat ID, attacker/request,
expected safe outcome, control code, named test/command, result, evidence layer
(unit/gate/fake/PostgreSQL/real integration), and remaining limits. Keep current
feature completion in STATUS and OpenAPI; do not mark a threat closed merely
because the PDF was added. Real-module races and section 11 attacks remain pending
until actually run. No runtime code or endpoint status changes with this adoption.

Adoption validation (November 21, 2026): the 31-page PDF matches the supplied
attachment byte for byte (SHA-256
`e32ba26b1cfa1e610a131c1cb7163f0fd6d6b9a013a9e3bf7e118cf32634810e`).
All 38 relative Markdown links in the changed documents resolve; `git diff --check`
passes. Self-review confirmed documentation-only scope and removal of obsolete
shared model links. `python -m ruff check .` and `python -m ruff format --check .`
could not run because Ruff is not installed. `python -m pytest` stopped during
collection because `flask_wtf` is missing. No PostgreSQL/integration results or
independent AI review are claimed for this branch. Required CI and independent
review must be completed before merge; this adoption does not authorize self-merge.

### Coupons and Finance evidence (Mhamad, branch `mhamad/coupons`)

Threat IDs are the PDF's. Layers: *unit* = service functions on SQLite; *HTTP* = Flask
test client on SQLite through the central guard; *PostgreSQL* = real threads, a
barrier and independent connections. "Fakes" means checkout ran with the contract
fakes for inventory and the gateway; the coupon module is always the real one.
Results for the current head (November 22, 2026): `python -m pytest -m "not postgres"`
649 passed; Ruff check and format pass. The last local `python -m pytest -m postgres`
run (14 passed) predates this head, which adds a lock-wait assertion to the two coupon
races in `tests/test_coupons_postgres.py`, so the CI `postgres` job on this head is the
current PostgreSQL evidence. No threat is closed by this evidence until the W4 rerun
with real modules.

| Threat | Attack or request | Expected safe outcome | Control code | Named tests | Layer | Remaining limits |
| --- | --- | --- | --- | --- | --- | --- |
| T10 | Eight buyers race for a two-use coupon; one buyer fires one code eight times with different keys; checkout or preview with an expired or not-yet-valid code | Exactly `max_uses` redemptions, one per buyer, losers refused with 409 in the locked quote before any charge; outside `valid_from <= now < valid_until` (UTC) is 422; preview never reserves a use or waits on the lock | `services/coupons.py`: `quote_coupon` (`FOR UPDATE`, `populate_existing`), `redeem_coupon` (conditional `UPDATE ... WHERE uses_count < max_uses`, unique `coupon_once_per_buyer`) | `test_coupons_postgres.py::test_many_buyers_racing_for_a_two_use_coupon_redeem_it_exactly_twice`, `::test_one_buyer_sending_one_code_in_parallel_gets_one_discount`, `::test_preview_never_reserves_or_waits_for_a_checkout_holding_the_coupon`; `test_checkout_postgres.py::test_two_buyers_racing_for_the_last_coupon_use_redeem_it_once`, `::test_one_buyer_two_keys_cannot_use_a_coupon_twice_concurrently`; `test_coupons.py::test_validity_window_is_inclusive_start_exclusive_end_in_utc` (fixed clocks), `::test_global_cap_and_once_per_buyer_are_checked_in_the_quote`, `::test_redeem_refuses_beyond_the_global_cap`, `::test_preview_does_not_reserve_a_use` | PostgreSQL with fakes; unit; HTTP | The two `test_coupons_postgres.py` races also fail unless at least one request waited on a lock (only the coupon row is contended), so they prove the requests overlapped; the two `test_checkout_postgres.py` races do not assert this yet. W4: rerun with Roua's inventory and Nour's gateway client. Checkout still answers 501 in the running app, so section 11 attacks 11 and 12 have not been run live |
| T15 | A script guesses coupon codes through preview, rotating IP addresses | 429 after 20 previews per minute per IP and, separately, per Buyer account; unknown, expired and not-yet-valid codes give one identical 422 | `coupon_routes.py` (two stacked limits; per-Buyer key adopts optional recommendation C3 for the coupon check only); `INVALID_COUPON` in `services/coupons.py` | `test_coupons.py::test_preview_limit_follows_the_buyer_across_ip_addresses`, `::test_preview_limit_also_applies_per_address`, `::test_unknown_and_expired_codes_give_the_same_answer`, `::test_preview_rejects_expired_and_unknown_codes_alike`; `test_http.py::test_checkout_and_coupon_rate_limits_are_independent` | HTTP | Checkout also checks codes and is limited per IP only on `main` (a second guessing path until a per-Buyer checkout key lands, owned by checkout). Exhausted or already-used codes answer 409, revealing only a code that can no longer be used. Limits are in-memory per process (CONTRACTS.md) |
| T16 | A redemption is rolled back (decline, later failure, outer rollback, or a SAVEPOINT rollback while the outer transaction commits) or a log line would carry codes or addresses | `coupon_created` only after the Finance commit; `coupon_redeemed` only when checkout's outermost commit succeeds and only for redemptions that commit (a SAVEPOINT rollback drops those recorded inside it); IDs and machine codes only | `coupon_routes.py` (`coupon_create`); `_audit_when_committed` hooks in `services/coupons.py` | `test_coupons.py::test_finance_creates_a_coupon_and_the_event_is_audited`, `::test_redemption_is_audited_only_after_commit`, `::test_savepoints_do_not_decide_the_redemption_audit`, `::test_redemption_undone_by_a_savepoint_is_not_audited`, `::test_declined_checkout_neither_redeems_nor_audits_a_use` | Unit; HTTP with fakes | Log retention and readers are a section 12B decision |
| T19 | Rounding edge prices (1005 at 15%, 1 cent at 50%) and a fixed discount larger than the subtotal | Half-up to the cent, never above the subtotal; preview shows the exact total checkout charges | `pricing.py` helpers called from `_discount` and `preview_coupon` | `test_coupons.py::test_percentage_discount_rounds_half_up_to_the_cent`, `::test_fixed_discount_is_capped_at_the_subtotal`, `::test_preview_rounds_half_up_and_caps_fixed_discounts`, `::test_preview_matches_checkout_to_the_cent` | Unit; HTTP with fakes | Recheck in the W4 rerun |
| T20 | Preview a cart from two sellers or above stock; a declined card with a coupon | Preview applies checkout's one-seller (422) and stock (409) rules; a decline stores Failed and leaves `uses_count` and `coupon_uses` unchanged | `preview_coupon`; redemption only after approval in the coordinator | `test_coupons.py::test_preview_applies_checkout_cart_rules`, `::test_declined_checkout_neither_redeems_nor_audits_a_use`; `test_checkout.py::test_declined_card_creates_failed_order_and_leaves_stock_and_coupon` (now with the real coupon module) | HTTP with fakes | W4 rerun with real modules |
| T25 | Finance lists payments; a Buyer, Seller or Admin tries | Finance gets IDs, status, amount, currency and time only, no contact data or address; every other role 403 | `payment_json` in `coupon_routes.py` | `test_coupons.py::test_finance_lists_payments_with_amounts_and_ids_only`, `::test_only_finance_can_view_payments`, `::test_admin_cannot_view_payments_and_visitor_must_log_in`, `::test_payment_list_is_capped_at_100` | HTTP | Capped at 100 with no pagination yet. Matches the 12B T25 proposal "Finance: amounts and IDs", which the team has not yet recorded as a decision |
| T03, T17 | A dual-role Seller previews their own or a Draft product; Admin creates a coupon (section 11 row 16) | 403 denied by P3; 403 denied by RBAC | Central guard (`@protected`) on both routes | `test_coupons.py::test_preview_is_governed_by_rbac_and_p3`, `::test_admin_is_denied_coupon_creation_by_rbac`, `::test_only_finance_can_create_coupons` | HTTP; live Compose probe (Admin create 403) | None specific to coupons |
| T27 | One person registers many Buyer accounts to farm one coupon | Loss bounded by the global cap, which holds under races | `coupon_usage_bounds` check constraint (`models.py`) and the conditional counter update | `test_constraints.py::test_coupon_usage_cap_is_a_database_constraint`; `test_coupons_postgres.py::test_many_buyers_racing_for_a_two_use_coupon_redeem_it_exactly_twice` | PostgreSQL with fakes | **Decision open** (section 12B, Mhamad and Joud); nothing here records it as accepted |

### Inventory service evidence (Roua, `codex/roua-inventory`, November 22, 2026)

The production `marketplace/services/inventory.py` implements the two unchanged
interfaces. Both use the caller's Session and leave transaction completion to
checkout. Product SELECTs order by ID; locked reads use `FOR UPDATE` and
`populate_existing=True`. Stock changes use one conditional SQL subtraction per
product (`stock >= quantity`), with ORM synchronization and no second Python
subtraction. Missing/Draft products raise generic `ValidationError` (422), stock
shortages raise `ConflictError` (409). Inputs remain checkout's validated unique
items; defensive quantity/duplicate checks also protect the write boundary.
No schema, policy, HTTP behavior or UI changes; OpenAPI remains unchanged and
checkout stays `integration-pending` while the gateway client is absent.

Evidence layers: direct service tests run on SQLite and PostgreSQL;
`tests/checkout_fakes.py::ports` now uses real inventory and coupon services,
but its gateway is still an in-memory test double. Those HTTP/race tests do not
prove persisted gateway idempotency or full payment integration. The PostgreSQL
service races use independent Sessions and connections, an Event, and an observed
`pg_blocking_pids` wait before the winner commits; they contain no gateway fake.

| Threat | Attack/request and safe outcome | Control and named evidence | Layer and remaining limits |
| --- | --- | --- | --- |
| T09 | Competing purchases of all remaining stock; a stale precheck must not oversell | `inventory.py` sorted locks, refreshed SELECT, bounded UPDATE; `test_inventory.py::test_competing_decrements_wait_and_cannot_oversell` (locked-load and stale-precheck variants), `::test_locked_read_refreshes_stale_identity_map`, `::test_conditional_failure_leaves_partial_work_for_caller_rollback`; `test_checkout_postgres.py::test_two_buyers_racing_for_the_last_unit_produce_one_paid_order` | Direct PostgreSQL plus checkout with real inventory/coupons and fake gateway; W4 live/full gateway rerun pending. Seller-edit compatible locking remains Seller-handler work |
| T20, T21 | Decline or a later failure must not leave consumed stock or partial marketplace writes | `inventory.py` never commits, rolls back or opens a connection/transaction; `test_inventory.py::test_decrement_once_and_caller_rollback_restores_all_rows`, `::test_caller_commit_persists_exactly_one_decrement`; `test_checkout.py::test_declined_card_creates_failed_order_and_leaves_stock_and_coupon`, `::test_failure_after_real_inventory_decrement_rolls_back_checkout`, `::test_products_from_two_sellers_are_rejected` | Direct SQLite/PostgreSQL; checkout HTTP with fake gateway. The T40 charge/marketplace commit gap remains explicit |
| T01, T02 | Draft/missing products must not become purchasable or disclose product details | `load_checkout_products` uses generic unavailable error and current DB publication state; `test_inventory.py::test_load_rejects_unavailable_products_and_insufficient_stock`, `::test_locked_read_refreshes_stale_identity_map` | Direct SQLite/PostgreSQL. This supports Draft rejection only; ownership, seller verification and real Seller handlers remain central policy/owner work; no claim that T01/T02 are closed |
| T04 | Stock helper must not introduce order transitions | Only Product stock is updated; no Order/state-machine code changed. Existing `test_checkout.py::test_declined_card_creates_failed_order_and_leaves_stock_and_coupon` still passes with real inventory | Checkout HTTP with fake gateway; real ship/deliver handlers remain out of scope |
| T14 | Product-ID SQL payload must be treated as a bound value; errors must not expose SQL/product data | SQLAlchemy expressions bind IDs and quantities; `test_inventory.py::test_load_rejects_unavailable_products_and_insufficient_stock` covers a SQL payload as a missing bound ID and generic missing/Draft errors | Backend-only service, no new templates or HTML. Existing page escaping evidence is unchanged; no new page claim |
| T16, T25 | Rolled-back stock must not create committed payment/state audit facts or leak customer data | Inventory emits no premature outcome events and handles only Product rows; coordinator still owns committed outcome audit; `test_checkout.py::test_approved_checkout_is_paid_at_server_prices_and_audited`, `::test_unverifiable_gateway_result_never_creates_an_order`, `::test_failure_after_real_inventory_decrement_rolls_back_checkout` (no committed outcome audit on failure) | Existing audit/HTTP tests now run with real inventory; no new response/log fields. Role-specific Seller responses and log retention decisions remain open |

Initial author validation and self-review results are recorded below; the later
independent review and follow-up validation are recorded separately afterwards.

PostgreSQL validation used fresh `inventory_test` and `gateway_inventory_test`
databases in a disposable PostgreSQL 17 container, with separate Alembic histories.
No project/demo databases were used. Windows application policy blocked the native
psycopg DLL; database checks therefore ran in Linux Python 3.12.13 containers with
the current source mounted and the pinned dependencies. Exact database commands:

- `python -m alembic upgrade head` and `python -m alembic -n gateway upgrade head`: passed.
- `python -m alembic check` and `python -m alembic -n gateway check`: passed, both reported no new upgrade operations.
- `python -m pytest -m postgres`: **35 passed, 670 deselected** in 17.55s. One harmless pytest cache permission warning on the Windows bind mount. This run preceded the extra SQL-payload parameter below; production inventory code was unchanged afterwards.
- Final `python -m pytest tests/test_inventory.py -m postgres -p no:cacheprovider`: **22 passed, 20 deselected** in 2.34s, including that new SQL-payload case and both observed-lock-wait races.
- Final `.venv/Scripts/python -m pytest` (Windows Python 3.13.9): **671 passed, 36 skipped** in 245.49s. All skips require PostgreSQL URLs, deliberately unset on the host; PostgreSQL evidence is the separate Linux runs above.
- `python -m ruff check .`: passed.
- `python -m ruff format --check .`: passed (69 files already formatted).
- `git diff --check`: passed.
- `python -m pip check` in the local virtual environment: passed.

Self-review inspected the actual tracked diff and both new files against the
contracts and unchanged checkout caller: sorted lock acquisition, stale state
refresh, one bounded SQL subtraction, no transaction ownership, safe exceptions,
rollback behavior and honest gateway evidence boundaries. No blocker found.
At that initial validation point no separate AI review had been reported and no
remote CI or local Compose smoke result was claimed. Section 11 real-gateway
attacks remain pending. See the follow-up record below for the subsequent review
and publishing authorization; merging remains unauthorized.

#### Independent review and opposite-order race follow-up

The user reports that a separate AI review found no blocking findings or contract
violations and suggested one optional live multi-product race with opposite
product-ID input orders. The reviewer's identity/model, exact independently run
commands/results, and whether the complete diff and contracts were supplied have
not been provided here; those details remain unverified. In particular, the
PostgreSQL results above were executed by the authoring session, not independently
by that reviewer. This record attributes the review conclusion to the user's
report rather than inventing independently executed checks.

Implemented the suggestion in
`tests/test_inventory.py::test_overlapping_products_in_opposite_input_orders_complete_without_deadlock`:
two independent PostgreSQL Sessions request the same two products in ascending
and descending ID order, with quantities one and two. A three-party Barrier has
a five-second timeout; a gate transaction locks the first shared product and the
observer requires both workers to be in actual `pg_blocking_pids` waits within
five seconds before releasing it. Each worker has a ten-second SQL statement
timeout and futures have twelve-second result timeouts. The gate lock is always
released in `finally`, including assertion failures. Both callers must commit;
final stocks must equal `{first: 2, second: 2, untouched_draft: 5}` exactly.
This adds direct PostgreSQL evidence for T09/T21 (A14), without a fake gateway,
new interfaces, helper transaction ownership, schema, policy, or UI changes.
It complements, rather than closes, the real-gateway W4 integration work.

The user authorized committing and pushing `codex/roua-inventory` and opening a
PR into `main`; no merge or teammate messages are authorized. The unrelated
untracked `lecture slides/` directory is deliberately excluded from staging.
Follow-up author-run validation and latest-commit CI results are recorded in the
PR; independently executed reviewer checks are identified separately if supplied.


Follow-up author-executed checks (Linux Python 3.12.13, PostgreSQL 17, fresh
`inventory_test` and `gateway_inventory_test` databases; November 22, 2026):

- Both `python -m alembic upgrade head` and `python -m alembic -n gateway upgrade head` passed.
- `python -m pytest tests/test_inventory.py -k opposite_input_orders -p no:cacheprovider`: **1 passed, 42 deselected** in 0.72s.
- `python -m ruff check .`: passed.
- `python -m ruff format --check .`: passed, 69 files already formatted.
- `python -m pytest -p no:cacheprovider`: **708 passed, 0 skipped** in 145.36s. This includes all 37 PostgreSQL cases and the new opposite-order race. The cache provider alone was disabled to avoid Windows bind-mount cache permissions; no test marker was excluded.
- `git diff --cached --check`: passed. Final self-review of all nine staged files found no blocker; no lecture or unrelated files were staged. Production interfaces and transaction ownership are unchanged by the follow-up.

These are author-run results, not independently executed reviewer checks. Native
Windows PostgreSQL execution remains unavailable because of the previously
observed psycopg DLL application-control restriction; Linux execution succeeded.
Local full Compose smoke and live real-gateway attacks were not run. The PR will
record `quality`, `postgres`, and `compose-smoke` results for its exact head;
no merge is authorized.

### Seller product backend evidence (Roua, `codex/roua-product-api`)

Scope: GET/POST `/api/seller/products`, PATCH `/api/seller/products/{product_id}`,
and POST `/api/seller/products/{product_id}/publish` only. The four affected
OpenAPI `x-status` values change to `implemented` and their obsolete foundation
501 response entries are removed; all other operations, request/response schemas,
policy configuration and model/migration files are unchanged. Seller HTML routes remain labelled 501 stubs. Inventory is preserved.

`marketplace/product_routes.py` replaces the four stubs through the existing route
registration architecture and reuses `routes.product_json`. Lists filter by the
session Seller ID in SQL, order by ID, and apply LIMIT 100 before ORM loading.
Creation requires the four contracted fields, generates an ID, sets server-derived
ownership and always stores Draft. PATCH requires at least one editable field and
changes only supplied fields. No status, owner, verification, ID or currency input
is accepted. Integers are strict (no booleans/floats/coercion), monetary and stock
bounds match OpenAPI, names/descriptions are trimmed and bounded, and NUL/unpaired
surrogates are rejected as unstorable text. Unknown fields/business input are 422;
malformed JSON is 400 and wrong JSON media types are 415 through shared handlers.

Publish accepts **no body bytes** (including no `{}` or `null`); a nonempty body is
422. A repeated permitted publish returns the current Published product with 200,
without inventing a new state-transition rule or emitting another change event.
An unchanged PATCH similarly emits no change event. Missing mutation resources
are 404 from the product context loader; a different Seller's resource is denied
403 by central P1. Public hidden Drafts remain 404. No central policy is replaced.

Mutations validate before locking, then adopt the request Session's active
transaction: `User FOR SHARE` -> one `Product FOR UPDATE`, each with
`populate_existing=True`. They check the current session version and reauthorize
through the central policy using fresh actor/resource rows before writing. The
user lock serializes role, verification and suspension changes; the product lock
is compatible with checkout/inventory. PATCH `stock` is the contracted **absolute
count**, not a delta/reservation; competing operations have serialized semantics.
Metadata-only edits preserve stock decrements committed while the edit waited;
partial edits never write omitted fields. No optimistic version/schema change or
new inventory commit behavior is introduced. The outer product handler owns
commit/rollback. Response data is snapshotted before releasing locks. Events
`product_created`, `product_updated`, `product_published` use existing `audit.emit`
allowlisted IDs/action/resource fields after commit only, with no raw product text.
DB exceptions return a generic 500 with rollback; logging failures do not retry or
undo a committed write.

| Threat / acceptance | Attack or sequence and expected safe outcome | Control / named tests | Evidence layer and limits |
| --- | --- | --- | --- |
| T01, T06, T25 / A09 | Change product/owner IDs; request another seller's list; ask for over 100 results. No cross-owner rows or mutations; only Product response fields | SQL owner predicate, central P1 and explicit serializer; `test_product_api.py::test_own_listing_filters_before_limit_and_orders_in_sql` (observes only 100 own Product rows materialized), `::test_cross_owner_and_missing_resources_are_denied`, `::test_noncontracted_fields_are_rejected` | Real route/SQLite; actual PostgreSQL ownership change recheck below. No Seller order views claimed |
| T02, T05, T06 / A09 | Unverified seller forges status/verification or loses verification after the gate. Draft creation/edit only; publish and Published edits denied | Central P2 on both gate and locked recheck; `::test_creation_is_draft_and_uses_server_identity`, `::test_unverified_seller_can_edit_draft_but_not_publish_or_edit_published`, `::test_current_locked_attributes_override_gate_state`; `test_product_api_postgres.py::test_mutation_rechecks_actor_after_a_concurrent_commit`, `::test_mutation_rechecks_product_after_a_concurrent_commit` | Real route/SQLite and PostgreSQL with observed lock waits, separate connections and committed changes between gate and locked read. No fake policy decisions |
| T07, T13 / A04, A09 | Visitor/other role/suspended account calls a mutation; missing CSRF; session revoked after gate. Deny, no product change | Existing policy/session/CSRF plus fresh version check; `test_product_api.py::test_authentication_and_roles_are_required`, `::test_product_mutations_require_csrf`, `::test_suspended_session_cannot_use_product_api`; PostgreSQL actor cases include role, suspension, verification and version | Real route/SQLite and PostgreSQL. Existing gate denial codes preserved; a revocation discovered inside the transaction is generic 403 |
| T09, T20, T21 / A14 | Metadata edit waits behind inventory decrement; two partial edits overlap; stock edit precedes checkout; checkout precedes metadata edit. Serialize, preserve unsent fields/stock, refuse exhausted stock before charge, retain order snapshots | User/product lock order and refreshed ORM state; `test_product_api_postgres.py::test_metadata_edit_waits_for_inventory_and_preserves_stock_decrement`, `::test_parallel_partial_updates_preserve_both_changes`, `::test_stock_edit_before_checkout_is_seen_before_any_charge`, `::test_checkout_before_metadata_edit_keeps_stock_and_order_snapshots` | Direct real PostgreSQL inventory/edit test has no fake gateway. The two checkout cases use real inventory/coupons plus FakeGateway, not end-to-end payment evidence. W4 still pending |
| T14, T25 | Inject SQL/script product names, malformed shapes/types, negative/oversized values, booleans or invalid text. Treat stored text as data; reject invalid input safely; public catalog excludes Drafts | ORM bound values, explicit validation/serialization and existing Jinja escaping; `test_product_api.py::test_input_types_and_bounds`, `::test_request_must_be_a_nonempty_json_object`, `::test_json_transport_errors_use_shared_envelope`, `::test_published_catalog_and_search_stay_draft_free_and_escape_names` | Real route/SQLite, existing catalog page only. No new page or template; raw HTML strings remain valid JSON text, escaped on existing HTML render |
| T16, T21 | Commit fails after the write is flushed, or a change is logged before persistence. Roll back and emit no successful operation event; success visible to a separate connection when audited | Handler owns transaction and audits only after commit; `test_product_api.py::test_commit_failure_rolls_back_and_emits_no_success_audit`, `::test_success_events_follow_the_database_commit`, `::test_draft_patch_publication_and_noop_publish` | Real route/SQLite with injected commit failure and actual post-commit visibility. Audit retention remains a section 12B decision |
| T08, T19, T20 | Product price/name edits rewrite earlier purchases. Stored order-item name/price stay unchanged | Product-only updates; `test_product_api.py::test_product_edits_do_not_rewrite_order_item_snapshots`; PostgreSQL checkout-before-edit case above | Real checkout/inventory/coupons with FakeGateway. T40 cross-database recovery limit remains unchanged |

Lecture context consulted from the user's local, untracked copies (not added to
this change): `Access_Control_Attacks.pdf` (object-level checks, deny by default,
server-trusted attributes); `API_security_OWASP_Top10_Flask.pdf` (API1 BOLA, API3
property allowlists/minimal responses, API4 limits, API5 function authorization);
`Business_Logic_Vulnerabilities_illustrated.pdf` (server-side business invariants);
`CSRF_revised.pdf` (tokens in addition to SameSite); `SQL_Injection.pdf` (ORM bound
values and safe errors). Their sample roles, payloads and HTTP codes are examples,
not replacement contracts; for example invalid business fields use this project's
422 rather than adopting a lecture example's 400. No assignment-versus-contract
conflict requiring a change was found. T42 remains an optional proposal: this PR
does not change whether already-Published suspended sellers' listings are public.

At the initial product API handoff, no separate AI review had been reported.
The user subsequently supplied independent-review findings; the correction record
below distinguishes those findings from author-run checks. No commit, push, PR,
merge or teammate message is authorized at delivery. Coordination drafts:

- Abd Rahman: Product APIs use `User FOR SHARE` then `Product FOR UPDATE` in the caller's request transaction; metadata PATCHes leave omitted stock untouched. A supplied stock value is an absolute count. Real PostgreSQL contention tests cover both edit/checkout orders, with the gateway still fake; rerun W4 with the real gateway once available.
- Joud / Zakaria: Product mutations reload/lock the Seller before central reauthorization. Keep verification/suspension writers compatible with that user-row lock; no policy configuration or account handler changes were made here.

Exact validation results and self-review follow below.


Initial author validation before the review corrections (November 22, 2026):

| Exact command | Result / environment |
| --- | --- |
| `python -m ruff check .` | Passed on the final source using `.venv/Scripts/python`; also passed in the initial Linux validation pipeline |
| `python -m ruff format --check .` | Passed, 72 files already formatted (final source, local venv; initial Linux pipeline also passed) |
| `python -m pytest tests/test_product_api_postgres.py -p no:cacheprovider` | 10 passed in 3.79s, Linux Python 3.12.13 / PostgreSQL 17 |
| `python -m pytest -p no:cacheprovider` | **858 passed, 0 skipped**, 174.22s, final complete Linux Python 3.12.13 run with both dedicated PostgreSQL URLs; includes all 47 PostgreSQL cases and 140 new route cases |
| `python -m alembic upgrade head`; `python -m alembic -n gateway upgrade head` | Both passed against the two dedicated test databases |
| `python -m alembic check`; `python -m alembic -n gateway check` | Both passed: no new upgrade operations |
| `git diff --check` | Passed; all three new source/test files were also inspected through `git diff --no-index -- /dev/null <file>` |

The cache provider alone was disabled for Linux pytest to avoid Windows bind-mount
cache permissions; no test marker or test was excluded. PostgreSQL ran only in
fresh, disposable `product_api_test` / `gateway_product_api_test` databases, never
project/demo databases. Native Windows PostgreSQL execution remains unavailable
under the previously observed psycopg DLL application-control restriction; Linux
execution succeeded. The final Ruff recheck used the local venv because the copied
Linux dependency cache omitted Ruff's standalone binary; both required Ruff checks
completed successfully locally. Local Compose smoke, remote CI and real-gateway
live/end-to-end attacks were not run for this uncommitted change.

The initial self-review covered the complete tracked diff and all three new files, routes and
policy metadata, input/response schemas, user-before-product lock order, current
attribute rechecks, transaction ownership, post-commit event timing, errors and
all test evidence labels. It missed the two subsequently reported findings below.
At that initial snapshot, semantic comparison confirmed that OpenAPI changed only
the four affected `x-status` values; the follow-up also removes their obsolete
501s. Models, merged inventory,
checkout, policy configuration and shared contracts have no diff. All 16 untracked
lecture files were hash-checked against their temporary preservation stash and
are unchanged. At that snapshot nothing was staged or committed and no separate
AI review had been reported. The later review report does not imply any push, PR,
merge or teammate message.

#### Independent review corrections: denial audit and obsolete 501 responses

The user reports a separate AI review identifying a priority-P2 unaudited locked
actor/session rejection and a priority-P3 obsolete 501 documentation issue, plus
an optional absolute-stock PATCH concurrency case. These review priority labels
are not the policy module's P1-P4 IDs. The reviewer's identity/model, full transcript,
and independently executed command/results were not supplied. The authoring
session independently reproduced both reported defects before modifying runtime
code or OpenAPI: `python -m pytest tests/test_product_api.py -k
'locked_actor_session_denial or unimplemented_operations' -q` failed **7 cases,
140 deselected**, in 2.75s. Six create/PATCH/publish cases returned 403 with no
structured denial; the seventh found an obsolete 501 entry. This reproduction is
author-executed evidence, not an assertion about checks run by the independent
reviewer. Earlier 858-pass results above are historical author results and did not
cover these regressions. At that correction handoff, no separate follow-up AI
review of the fixes had yet been reported; the subsequent review is recorded below.

Corrections:

- T16/T07/T05/T25: before raising `AuthorizationDenied` for a missing locked actor
  or changed session version, `product_routes.py` calls the existing central
  `audit.authorization_decision` helper with `allowed=False`, policy `account`,
  safe reason `actor_missing` or `session_revoked`, trusted actor ID, action and
  Product resource metadata. The 403/rollback path is unchanged; no session version,
  cookie, token or session payload is logged. The helper remains unchanged.
  `test_locked_actor_session_denial_is_audited_without_product_success` covers both
  failure branches on all three mutation operations, exact allowlisted event
  fields, request correlation, no product mutation and no product success event.
  The PostgreSQL actor-recheck test now also asserts the denial event and absence
  of product success events after real concurrently committed session revocation.
- Documentation: removed `responses['501']` only from the four implemented Seller
  product API operations. Real Seller HTML/page stubs and all other operations
  retain their responses. `test_only_unimplemented_operations_keep_foundation_stub_responses`
  guards the correction, and a semantic comparison confirms the four removals are
  the only further OpenAPI changes beyond the original four status updates.
- T09/T20/T21: new PostgreSQL
  `test_checkout_before_absolute_stock_patch_replaces_stock_without_rewriting_snapshots`
  shares synchronization with the existing metadata-edit case. Checkout holds
  the product lock while the PATCH is observed in `pg_blocking_pids`; release lets
  checkout decrement 5 -> 3 and commit. The waiting PATCH's locked authorization
  hook must observe 3 before it explicitly replaces stock with 9 (not 7 or 12).
  Both the returned product and final DB stock must be exactly 9. A simultaneous
  product name/price edit leaves order-item name `Original name`, price 1000,
  quantity 2, and Paid order total 2000 unchanged. Events have five/fifteen-second
  bounds, DB statement timeout is ten seconds, future waits are twelve seconds,
  and release runs in `finally`. Both HTTP operations use independent connections
  and actual product/inventory/checkout code. The gateway is still fake; this does
  not close W4 or prove full payment integration. The original metadata-only case
  remains and still requires stock 3.

Focused corrected regression run on the final source:
`python -m pytest tests/test_product_api.py -k
'locked_actor_session_denial or unimplemented_operations' -q`: **7 passed,
140 deselected**, 2.74s. This was run by the authoring session using the local venv.
Final full-suite, dedicated PostgreSQL and static-check results follow below.


Correction validation (author-executed, November 22, 2026):

| Exact command | Current result |
| --- | --- |
| `python -m ruff check .` | Passed using the repository venv |
| `python -m ruff format --check .` | Passed; 72 files already formatted |
| `python -m pytest tests/test_product_api.py -k 'locked_actor_session_denial or unimplemented_operations' -q` | 7 passed, 140 deselected, 2.74s (after the initial 7 failing reproductions) |
| `python -m pytest tests/test_product_api_postgres.py -p no:cacheprovider` | **11 passed**, 4.42s, dedicated PostgreSQL 17 / Linux Python 3.12.13 |
| `python -m pytest -p no:cacheprovider` | **866 passed, 0 skipped**, 168.91s, final Linux Python 3.12.13 run including all **48 PostgreSQL cases** |
| `python -m alembic upgrade head`; `python -m alembic -n gateway upgrade head` | Passed against fresh `product_api_review_test` and `gateway_product_api_review_test` databases |
| `git diff --check` | Passed |

Both databases were dedicated to this correction run in a disposable PostgreSQL
container and removed after validation. No shared/demo database was used. Only
the pytest cache provider was disabled to avoid bind-mount cache permissions;
all tests were selected. Native Windows PostgreSQL remains unavailable under the
previously observed psycopg DLL policy restriction; the required database/full
checks succeeded in Linux instead. Remote CI, local Compose smoke and real-gateway
live attacks were not run for this uncommitted correction. Earlier reported run
counts remain above as historical evidence, not substituted for these reruns.

Correction self-review inspected the actual updated runtime helper call, all
new/modified regressions and concurrency synchronization, OpenAPI semantic diff,
and acceptance/threat records, including untracked source files. No remaining
finding identified. No changes to central policy/audit helpers, inventory,
checkout, models, migrations, authorization configuration or agreed internal
interfaces. All 16 lecture PDFs still match their original preservation hashes;
other uncommitted work was retained. At that correction handoff, everything was
unstaged and uncommitted on `codex/roua-product-api`, with no commit, push, PR,
merge, teammate message or separate AI follow-up review yet reported.


#### Independent follow-up review and publishing handoff

The user subsequently reports that the independent follow-up AI review confirmed
both findings resolved, with no new blocking findings. Its reported checks were
**147 passing tests and 11 PostgreSQL skips**. The reviewer did not thereby
reproduce PostgreSQL concurrency results. The exact reviewer command, reviewer
identity/model and full transcript have not been supplied here; none is invented.
Those user-reported independent results are separate from the author's earlier
**866 passed, 0 skipped** Linux Python 3.12.13 run with **48 actual PostgreSQL
cases**, and the author's focused **11 passed** dedicated PostgreSQL run. The
original review, before/after reproductions and correction details remain above.
No implementation or test code changed after the reported follow-up review;
this handoff adds review provenance and publishing status documentation only.

The user now authorizes committing and pushing `codex/roua-product-api` and opening
a PR into `main`. The final staged scope is limited to the product API module,
route registration, the two product API test files and the four affected
documentation files. The 16 unchanged lecture PDFs and unrelated files are
excluded. Self-review checks the actual final staged diff. Latest-commit
`quality`, `postgres`, and `compose-smoke` results will be recorded in the PR.
No merge or teammate message is authorized.
