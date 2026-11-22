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
| A09 | Feature | Seller draft/edit/publish and own-order access; cross-owner calls denied | Roua |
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
