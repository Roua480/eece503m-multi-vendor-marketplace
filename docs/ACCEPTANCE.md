# Acceptance backlog

This is the team's running evidence log. Earlier review and validation records that it
cites by file name (for example SOUQ_REDESIGN.md, SECTION2_INTEGRATION.md, STATUS.md and the
December 1 submission validation) were removed from the final submission tree and remain
in git history.
This is separate from remote CI and the final submission-commit check.

`Foundation` checks run now. `Feature` checks are required before final submission
and are deliberately not represented by skipped or fake passing tests.

| ID | Stage | Check | Owner |
| --- | --- | --- | --- |
| A01 | Foundation | Clean startup, separate DBs, migrations and repeatable seed | Zakaria |
| A02 | Foundation | All actual routes have policy metadata and OpenAPI entries | Zakaria |
| A03 | Foundation | P1â€“P4 allow/deny, RBAC short-circuit, dual role, fail closed, configurable assignments | Zakaria |
| A04 | Foundation | Login, bad credentials, CSRF, session-version revocation, suspension | Joud/Zakaria |
| A05 | Foundation | Draft hidden from public, owner can see, published search works | Roua/Zakaria |
| A06 | Foundation | Signature tampering, wrong amount/currency/key/hash/status rejected | Nour/Zakaria |
| A07 | Feature | Register only Buyer, seller application keeps Buyer, staff separation | Joud |
| A08 | Feature | Admin must replace BOTH defaults; suspension kills existing sessions immediately | Joud |
| A09 | Feature | Seller draft/edit/publish and own-order access; cross-owner calls denied | Roua; product JSON APIs implemented/tested in `tests/test_product_api.py` and `tests/test_product_api_postgres.py`; Seller pages implemented on `codex/roua-seller-ui` with [W5 evidence](#seller-pages-and-escaping-evidence-roua-w5); Seller order JSON handlers are implemented in PR 3 (evidence below) |
| A10 | Feature | Server totals, strict quantities, single seller, unknown fields rejected | Abd Rahman; tests/test_checkout.py, tests/test_checkout_money_and_input.py |
| A11 | Feature | Approval Paid; decline Failed with unchanged stock/coupon; invalid signature never Paid | Abd Rahman/Nour. Coordinator regressions in `tests/test_checkout.py` and [real gateway HTTP evidence](#nour-payment-gateway-and-client). |
| A12 | Feature | Percentage half-up rounding, fixed cap, UTC boundaries, expiry, global cap, once per buyer | Mhamad; tests/test_coupons.py (`test_validity_window_is_inclusive_start_exclusive_end_in_utc` with fixed clocks, `test_percentage_discount_rounds_half_up_to_the_cent`, `test_fixed_discount_is_capped_at_the_subtotal`, `test_global_cap_and_once_per_buyer_are_checked_in_the_quote`, `test_preview_matches_checkout_to_the_cent`) |
| A13 | Feature | Same checkout retry yields same order/charge; different payload same key gives 409 | Abd Rahman/Nour. Checkout regressions in `tests/test_checkout.py` and [real gateway replay and recovery evidence](#nour-payment-gateway-and-client). |
| A14 | Feature | Concurrent PostgreSQL last-unit checkouts: at most one Paid, stock never negative | Roua/Abd Rahman. Direct inventory races in `tests/test_inventory.py` and [last-unit checkout with the real gateway](#nour-payment-gateway-and-client). |
| A15 | Feature | Concurrent PostgreSQL last coupon use and same-buyer use: no over-redemption | Mhamad/Abd Rahman. Coupon service races in `tests/test_coupons_postgres.py` and [last-coupon and same-Buyer checkout races with the real gateway](#nour-payment-gateway-and-client). |
| A16 | Feature | Concurrent gateway identical key creates one charge; altered payload gives 409 | Nour. [PostgreSQL concurrent charge evidence](#nour-payment-gateway-and-client). |
| A17 | Feature | Paid to Shipped to Delivered only, with wrong-owner, skipped and repeated actions denied | Roua/Nour. Real Seller and Buyer handlers tested over fixture orders, including PostgreSQL delivery contention. [Evidence below](#buyer-orders-and-delivery-evidence-nour-w3w5). |
| A18 | Feature | Buyer/Seller web flows work; Admin/Finance API-only demo works | All. Buyer orders page, escaping and delivery interaction are covered below. Overall web flow acceptance still includes Seller pages and real checkout/payment integration. |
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

The numbered sections in this historical evidence refer to the supporting v2
model. Use the [Souq final threat model](threat_model/Souq_Threat_Model_Final.pdf)
as the official submission security document, including the AWS extension.

Use the agreed [v2 model](threat_model/Marketplace_Threat_Model_v2.html#s8), sections 8-12,
as the security baseline for A20. T01-T27 retain their meanings; T40-T42 are added.
The old shared register is superseded. The v2 model's historical evidence labels are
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
with real modules. Real-gateway evidence was added separately in PR #26 (see "W4 final verification"); the tests named here keep their original setup.

Update, November 29-30, 2026 (Finance actor recheck,
[PR #34](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/34),
rebased on `main` at `7be5fba`).
Since PR #9, "fakes" in the rows below means the gateway only: checkout runs with
Roua's real inventory and the real coupon module. This change adds the Section 2
Finance actor recheck (T06/T07/T16 row below). It changes only coupon creation, so
the real-gateway coupon evidence of PRs #17 and #26 stands ("W4 final verification":
`test_gateway_postgres.py::test_checkout_races_using_real_gateway` for the
last-coupon and per-buyer races, and the Section 2 real-gateway scenario for coupon
reuse and a declined card with a coupon).

Results on the branch head (after the independent-review fixes): Ruff check and
format pass; `python -m pytest -m "not postgres"`: 1353 passed. Browser-controller
tests pass (account 86, buyer orders 2, seller 9, theme 5). PostgreSQL ran locally
only on November 28, on this change before its rebase (`main` at `9e3839f`): 103
passed, including the four new lock-wait cases and every coupon race. Local Docker
was unavailable afterwards, so CI is the current PostgreSQL evidence:
[CI #139](https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/46402002186)
passed `quality`, `postgres` and `compose-smoke` on the pre-rebase head `a70a57e`.
The November 30 rebase onto `7be5fba` brought in documentation changes only, and
CI on the rebased head must pass before merge. The new recheck tests fail when the handler's locked
recheck is removed (checked on SQLite and PostgreSQL).

| Threat | Attack or request | Expected safe outcome | Control code | Named tests | Layer | Remaining limits |
| --- | --- | --- | --- | --- | --- | --- |
| T10 | Eight buyers race for a two-use coupon; one buyer fires one code eight times with different keys; checkout or preview with an expired or not-yet-valid code | Exactly `max_uses` redemptions, one per buyer, losers refused with 409 in the locked quote before any charge; outside `valid_from <= now < valid_until` (UTC) is 422; preview never reserves a use or waits on the lock | `services/coupons.py`: `quote_coupon` (`FOR UPDATE`, `populate_existing`), `redeem_coupon` (conditional `UPDATE ... WHERE uses_count < max_uses`, unique `coupon_once_per_buyer`) | `test_coupons_postgres.py::test_many_buyers_racing_for_a_two_use_coupon_redeem_it_exactly_twice`, `::test_one_buyer_sending_one_code_in_parallel_gets_one_discount`, `::test_preview_never_reserves_or_waits_for_a_checkout_holding_the_coupon`; `test_checkout_postgres.py::test_two_buyers_racing_for_the_last_coupon_use_redeem_it_once`, `::test_one_buyer_two_keys_cannot_use_a_coupon_twice_concurrently`; `test_coupons.py::test_validity_window_is_inclusive_start_exclusive_end_in_utc` (fixed clocks), `::test_global_cap_and_once_per_buyer_are_checked_in_the_quote`, `::test_redeem_refuses_beyond_the_global_cap`, `::test_preview_does_not_reserve_a_use` | PostgreSQL with fakes; unit; HTTP | The two `test_coupons_postgres.py` races also fail unless at least one request waited on a lock (only the coupon row is contended), so they prove the requests overlapped; the two `test_checkout_postgres.py` races do not assert this yet. Since PR #9 they run with Roua's real inventory and the fake gateway. Real-gateway last-coupon and per-buyer coupon races are `test_gateway_postgres.py::test_checkout_races_using_real_gateway` (see "W4 final verification"); the tests named here keep the fake gateway; section 11 attacks were run live (27/27) |
| T15 | A script guesses coupon codes through preview, rotating IP addresses | 429 after 20 previews per minute per IP and, separately, per Buyer account; unknown, expired and not-yet-valid codes give one identical 422 | `coupon_routes.py` (two stacked limits; per-Buyer key adopts optional recommendation C3 for the coupon check only); `INVALID_COUPON` in `services/coupons.py` | `test_coupons.py::test_preview_limit_follows_the_buyer_across_ip_addresses`, `::test_preview_limit_also_applies_per_address`, `::test_unknown_and_expired_codes_give_the_same_answer`, `::test_preview_rejects_expired_and_unknown_codes_alike`; `test_http.py::test_checkout_and_coupon_rate_limits_are_independent` | HTTP | Checkout also checks codes; it is limited per IP and per Buyer (CONTRACTS.md), and since PR #27 its IP budget runs before the central guard. Exhausted or already-used codes answer 409, revealing only a code that can no longer be used. Limits are in-memory per process (CONTRACTS.md) |
| T16 | A redemption is rolled back (decline, later failure, outer rollback, or a SAVEPOINT rollback while the outer transaction commits) or a log line would carry codes or addresses | `coupon_created` only after the Finance commit; `coupon_redeemed` only when checkout's outermost commit succeeds and only for redemptions that commit (a SAVEPOINT rollback drops those recorded inside it); IDs and machine codes only | `coupon_routes.py` (`coupon_create`); `_audit_when_committed` hooks in `services/coupons.py` | `test_coupons.py::test_finance_creates_a_coupon_and_the_event_is_audited`, `::test_redemption_is_audited_only_after_commit`, `::test_savepoints_do_not_decide_the_redemption_audit`, `::test_redemption_undone_by_a_savepoint_is_not_audited`, `::test_declined_checkout_neither_redeems_nor_audits_a_use` | Unit; HTTP with fakes | Log retention and readers are a section 12B decision |
| T19 | Rounding edge prices (1005 at 15%, 1 cent at 50%) and a fixed discount larger than the subtotal | Half-up to the cent, never above the subtotal; preview shows the exact total checkout charges | `pricing.py` helpers called from `_discount` and `preview_coupon` | `test_coupons.py::test_percentage_discount_rounds_half_up_to_the_cent`, `::test_fixed_discount_is_capped_at_the_subtotal`, `::test_preview_rounds_half_up_and_caps_fixed_discounts`, `::test_preview_matches_checkout_to_the_cent` | Unit; HTTP with fakes | Real-gateway evidence was added separately in PR #26 (see "W4 final verification"); the tests named here keep their original setup |
| T20 | Preview a cart from two sellers or above stock; a declined card with a coupon | Preview applies checkout's one-seller (422) and stock (409) rules; a decline stores Failed and leaves `uses_count` and `coupon_uses` unchanged | `preview_coupon`; redemption only after approval in the coordinator | `test_coupons.py::test_preview_applies_checkout_cart_rules`, `::test_declined_checkout_neither_redeems_nor_audits_a_use`; `test_checkout.py::test_declined_card_creates_failed_order_and_leaves_stock_and_coupon` (now with the real coupon module) | HTTP with fakes | Real-gateway evidence was added separately in PR #26; the declined-with-coupon case runs through the real gateway in `test_w4_real_gateway_postgres.py` |
| T25 | Finance lists payments; a Buyer, Seller or Admin tries | Finance gets IDs, status, amount, currency and time only, no contact data or address; every other role 403 | `payment_json` in `coupon_routes.py` | `test_coupons.py::test_finance_lists_payments_with_amounts_and_ids_only`, `::test_only_finance_can_view_payments`, `::test_admin_cannot_view_payments_and_visitor_must_log_in`, `::test_finance_reaches_every_payment_page_by_page` | HTTP | Paginated, at most 100 per page (List pagination section). Matches the 12B T25 proposal "Finance: amounts and IDs", which the team has not yet recorded as a decision |
| T03, T17 | A dual-role Seller previews their own or a Draft product; Admin creates a coupon (section 11 row 16) | 403 denied by P3; 403 denied by RBAC | Central guard (`@protected`) on both routes | `test_coupons.py::test_preview_is_governed_by_rbac_and_p3`, `::test_admin_is_denied_coupon_creation_by_rbac`, `::test_only_finance_can_create_coupons` | HTTP; live Compose probe (Admin create 403) | None specific to coupons |
| T27 | One person registers many Buyer accounts to farm one coupon | Loss bounded by the global cap, which holds under races; with the verified-phone gate on, one redemption per verified phone across accounts | `coupon_usage_bounds` check constraint (`models.py`) and the conditional counter update; Joud's verified-phone gate in `quote_coupon`/`redeem_coupon` (checked under the coupon row lock, backed by the unique `coupon_once_per_phone`) | `test_constraints.py::test_coupon_usage_cap_is_a_database_constraint`; `test_coupons_postgres.py::test_many_buyers_racing_for_a_two_use_coupon_redeem_it_exactly_twice`, `::test_accounts_sharing_a_verified_phone_race_for_only_one_redemption` | PostgreSQL with fakes | Joud's PR #12 (November 22) chose verified-phone mitigation rather than accepting the residual; no section 12B acceptance is recorded. The phone gate is off by default (`COUPON_REQUIRE_VERIFIED_PHONE=false`) and not live-tested because no SMS provider account exists. Several or recycled numbers still get through, so T27 is partly mitigated, not closed. See [Verified-phone promotion evidence](#verified-phone-promotion-evidence-t07-t15-t27) |
| T06, T07, T16 | A Finance officer is suspended, loses the Finance role, or has their session revoked or expire after the central guard allowed coupon creation (section 2 integration follow-up) | 403 `forbidden`; no coupon row and no `coupon_created` event; the guard's allow followed by exactly one final denial, correlated to the response's request ID | `coupon_routes.py` `coupon_create`: `_lock_actor` (User `FOR SHARE`, `populate_existing`), then `auth.authorize_account` (session checks, then central `authorize`) before `create_coupon`; the handler still owns the commit | `test_coupons.py::test_coupon_create_rechecks_the_locked_finance_actor` (version, suspension, role, expiry), `::test_coupon_create_share_locks_the_actor_before_touching_coupons`, `::test_database_failure_after_the_lock_creates_nothing_and_hides_the_error`, `::test_finance_creates_a_coupon_and_the_event_is_audited` (two allows); `test_coupons_postgres.py::test_finance_create_waiting_on_the_actor_lock_sees_the_committed_change` (real lock wait: suspension, version, role, valid control) | HTTP; PostgreSQL | The payment list is read-only and relies on the guard's check, like the other list endpoints. Preview is read-only; checkout rechecks its own locked Buyer row |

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
| T09 | Competing purchases of all remaining stock; a stale precheck must not oversell | `inventory.py` sorted locks, refreshed SELECT, bounded UPDATE; `test_inventory.py::test_competing_decrements_wait_and_cannot_oversell` (locked-load and stale-precheck variants), `::test_locked_read_refreshes_stale_identity_map`, `::test_conditional_failure_leaves_partial_work_for_caller_rollback`; `test_checkout_postgres.py::test_two_buyers_racing_for_the_last_unit_produce_one_paid_order` | Direct PostgreSQL plus checkout with real inventory/coupons and fake gateway; Real-gateway evidence was added separately in PR #26 (see "W4 final verification"); the tests named here keep their original setup. Seller-edit compatible locking remains Seller-handler work |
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
| T09, T20, T21 / A14 | Metadata edit waits behind inventory decrement; two partial edits overlap; stock edit precedes checkout; checkout precedes metadata edit. Serialize, preserve unsent fields/stock, refuse exhausted stock before charge, retain order snapshots | User/product lock order and refreshed ORM state; `test_product_api_postgres.py::test_metadata_edit_waits_for_inventory_and_preserves_stock_decrement`, `::test_parallel_partial_updates_preserve_both_changes`, `::test_stock_edit_before_checkout_is_seen_before_any_charge`, `::test_checkout_before_metadata_edit_keeps_stock_and_order_snapshots` | Direct real PostgreSQL inventory/edit test has no fake gateway. The two checkout cases use real inventory/coupons plus FakeGateway, not end-to-end payment evidence. Real-gateway evidence was added separately in PR #26 (see "W4 final verification"); the tests named here keep their original setup |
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

- Abd Rahman: Product APIs use `User FOR SHARE` then `Product FOR UPDATE` in the caller's request transaction; metadata PATCHes leave omitted stock untouched. A supplied stock value is an absolute count. Real PostgreSQL contention tests cover both edit/checkout orders, with the gateway still fake; rerun W4 with the real gateway once available. Real-gateway evidence was added separately in PR #26 (see "W4 final verification"); the tests named here keep their original setup.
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


### Seller order backend and shipping evidence (Roua, `codex/roua-seller-orders`)

Scope: GET `/api/seller/orders`, GET `/api/seller/orders/{order_id}`, and POST
`/api/seller/orders/{order_id}/ship`. These three OpenAPI operations change from
`stub` to `implemented` and lose only their obsolete foundation 501 responses.
All other operations, schemas, central policy/configuration, models/migrations,
checkout, product APIs and inventory remain unchanged. Seller HTML pages stay
501 stubs. On the updated-main snapshot (`1a3a282`), Buyer order routes were
stubs, so the Seller work exercised their gates. The
[Buyer W3/W5 evidence](#buyer-orders-and-delivery-evidence-nour-w3w5) supersedes
that gate-only evidence for Buyer orders and delivery.

`marketplace/seller_order_routes.py` reuses the shared `checkout_routes.order_json`
serializer and existing `routes.order_context`. Lists filter `Order.seller_id`
against the authenticated identity **in SQL**, order by ID and cap at 100 before
ORM loading. Detail/read operations do not change state. Responses contain exactly
the contracted Order/OrderItem fields, including historical snapshots and the
contracted shipping address, with no extra buyer contacts/payment data. Missing
and inaccessible orders get the same generic 403 under P1, as the shared contract
permits; RBAC denies before loading the resource.

Shipping accepts only a JSON object with `tracking_number`, text of 1-120 raw
characters. It trims surrounding whitespace, requires nonblank text and rejects
NUL/unpaired Unicode surrogates that cannot be stored safely in PostgreSQL. It
rejects all other fields/types without coercion. Shared 400/413/415 handlers remain
in force for malformed JSON, oversized bodies and unsupported media types. Names,
prices, addresses, roles, owners and client-sent status cannot be changed by ship.

The outer shipping handler adopts the existing request Session/transaction and
validates before taking `User FOR SHARE` then `Order FOR UPDATE`, both with
`populate_existing=True`. It checks the current session version and centrally
reauthorizes P1/P4 on fresh trusted rows before writing. Missing locked actors or
stale sessions emit the existing structured `authorization_decision` denial
(policy `account`, reason `actor_missing`/`session_revoked`) before 403; other
locked-stage denials are audited by `authorize`. No session secrets or versions
are logged. Verification is not a new shipping policy: an unverified Seller can
ship their own Paid order under the existing RBAC/P1/P4 configuration.

A conditional `UPDATE ... WHERE status = 'Paid'` atomically changes only status
and tracking to Shipped. This is a storage transition guard in addition to central
authorization; it does not copy the policy matrix or ownership/role checks into
the handler. An unexpected failed condition returns 409 with rollback. Ordinary
repeated/skipped shipping is already denied 403 by central P4. The response is
snapshotted while locked, then commit precedes the existing `order_state_change`
helper (`Paid` -> `Shipped`). A DB/commit failure rolls back both fields and emits
no successful state event. An audit-sink failure after commit does not undo/retry
the shipment. Order items, totals, payment data and inventory are never rewritten.

| Threat / acceptance | Abuse sequence and safe outcome | Control and named tests | Evidence layer / limits |
| --- | --- | --- | --- |
| T01/T06/T25, A09 | Change order/owner IDs, list another Seller's orders, request >100 or extra fields. Only own rows and contracted fields; missing and inaccessible orders share generic 403 | SQL owner predicate and shared serializer; `test_seller_orders.py::test_list_returns_only_own_orders_in_id_order_without_changing_state`, `::test_owner_filter_and_limit_apply_before_order_materialization` (exactly 100 own Order instances), `::test_missing_and_cross_seller_orders_have_same_generic_error`, `::test_shipping_rejects_extra_client_controlled_fields` | Real handlers on SQLite. Owner-change PostgreSQL recheck below. Order fixtures do not establish payment approval |
| T04/T05/T06, A17 | Ship Failed/Shipped/Delivered or repeat shipping with a different tracking number. Only Paid -> Shipped; preserve winning tracking | Central P1/P4 at gate and locked stage; conditional SQL transition; `test_seller_orders.py::test_shipping_permits_only_paid_orders`, `::test_tracking_boundaries_and_repeated_shipping`, `::test_conditional_write_refuses_a_state_change_after_authorization`; `test_seller_orders_postgres.py::test_shipping_rechecks_committed_order_state_or_owner` | Real route/SQLite plus independent PostgreSQL transactions. Conditional 409 test injects a same-transaction state change after authorization; not claimed as a real external race |
| T04/T16/T21, A17 | Two same-Seller requests pass the Paid gate concurrently. Exactly one succeeds; the other is centrally denied, no tracking overwrite, one committed state event | Order row lock, refresh and conditional update; `test_seller_orders_postgres.py::test_concurrent_shipping_has_one_transition_and_preserves_winning_tracking` | Real PostgreSQL, two authenticated HTTP clients/connections, Barrier(3) with 5s bound, both observed in lock waits before releasing a gate lock, SQL timeout 10s and future result timeout 12s. Assert 200/403, persisted tracking equals the winner, one Paid->Shipped event visible after commit and a P4 denial correlated to the loser |
| T07/T13/T16, A04/A17 | Revoke role/session or suspend after login or after the route gate; omit CSRF; missing locked actor. Deny without shipment and audit the locked rejection | Existing session/CSRF guard plus fresh user lock and structured denial helper; `test_seller_orders.py::test_routes_require_authenticated_seller`, `::test_revocation_applies_to_existing_session`, `::test_shipping_requires_csrf`, `::test_locked_recheck_denies_and_audits_current_state`; `test_seller_orders_postgres.py::test_shipping_rechecks_committed_actor_changes_and_audits_denial` | Real routes/SQLite with controlled post-gate changes, plus separate committed PostgreSQL user updates observed across a real lock wait. Missing actor result is simulated at the lookup in SQLite; no claim of deleting FK-referenced actors in PostgreSQL |
| T14/T25 | Send malformed/oversized bodies, wrong types, blank/overlong tracking or SQL/script strings. Safe validation/errors; strings remain data; no raw tracking/address in logs | Bound ORM values and strict allowlist; `test_seller_orders.py::test_shipping_rejects_invalid_shapes_types_and_tracking`, `::test_transport_errors_are_safe`, `::test_tracking_boundaries_and_repeated_shipping`, `::test_success_is_audited_after_commit_with_no_private_text` | Real route/SQLite; tracking can contain ordinary Unicode/HTML text per the contract and is returned as JSON data. No new HTML page or escaping claim |
| T16/T21 | A flushed shipment later fails commit, or success is logged too early. Rollback restores Paid/null tracking and emits no success; success visible to an independent connection when logged | Handler commit/rollback and typed audit helper; `test_seller_orders.py::test_success_is_audited_after_commit_with_no_private_text`, `::test_commit_failure_rolls_back_shipping_without_success_event`, `::test_audit_failure_does_not_retry_or_undo_committed_shipping`; PostgreSQL audit recorder independently reads Shipped when receiving the state event | Real SQLite/PG persistence, injected commit/audit failures. Audit retention remains an open section 12B decision |
| T20/T25, A17 | Read/ship after product price/name changes or overwrite financial/history fields. Historical item snapshots and totals unchanged; no stock changes | Shared stored-item serialization; `test_seller_orders.py::test_detail_uses_shared_contract_and_historical_snapshots`, PostgreSQL concurrent-shipping case | Fixture orders in each state, no gateway call/fake. Not checkout, payment verification or end-to-end evidence |
| T04, A17 | Buyer tries delivery before shipping, then after Seller shipment | Historical `test_seller_orders.py::test_buyer_delivery_gate_and_stub_are_preserved` recorded 403 before shipping and 501 afterward, with the order still Shipped | Superseded by `test_real_seller_shipping_then_buyer_delivery` in the [Buyer W3/W5 evidence](#buyer-orders-and-delivery-evidence-nour-w3w5) |

Lecture context: local untracked `Access_Control_Attacks.pdf` (object ownership,
server attributes, structured denial logging), `API_security_OWASP_Top10_Flask.pdf`
(BOLA, property allowlists and minimal responses),
`Business_Logic_Vulnerabilities_illustrated.pdf` (explicit workflow and simultaneous
requests) and `CSRF_revised.pdf` (tokens as well as SameSite). The lecture's example
409 for every invalid transition does not override this project's central P4 403;
no assignment/contract change is needed. No schema or shared interface changes.

Independent review, as reported by Roua, found no blocking defects. The reviewer
independently ran Windows checks: **898 passed, 56 PostgreSQL skips**. This does
not independently reproduce the author-reported Linux **954 passed**, including
**56 PostgreSQL cases**. The optional shared serialization optimization is deferred
and excluded from this PR. Draft handoff to Nour (not sent):

> Seller list/detail/ship APIs reuse the shared Order serializer and preserve the
> Buyer routes. Shipping commits Paid -> Shipped with tracking atomically after
> User FOR SHARE -> Order FOR UPDATE and fresh central P1/P4 checks. Use compatible
> fresh row locking for Shipped -> Delivered and preserve the shared snapshots.

The draft also requested a real ship/deliver check once Buyer delivery landed.
That check is recorded in the [Buyer W3/W5 evidence](#buyer-orders-and-delivery-evidence-nour-w3w5).

Exact validation and final self-review results follow below.


PR 3 validation (author-executed, November 22, 2026):

| Exact command | Result |
| --- | --- |
| `python -m ruff check .` | Passed using the repository venv |
| `python -m ruff format --check .` | Passed; 75 files already formatted |
| `python -m pytest -p no:cacheprovider` | **954 passed, 0 skipped**, 225.77s; final Linux Python 3.12.13 run including **56 PostgreSQL cases** and all 80 new fixture-based route cases |
| `python -m pytest tests/test_seller_orders_postgres.py -p no:cacheprovider` | **8 passed**, 4.52s, Linux Python 3.12.13 / PostgreSQL 17 |
| `python -m pytest tests/test_contract.py tests/test_authorization_routes.py tests/test_http.py -q` | **69 passed**, 22.62s, local venv |
| `python -m alembic upgrade head`; `python -m alembic -n gateway upgrade head` | Both passed against fresh dedicated `seller_orders_test` and `gateway_seller_orders_test` databases |
| `python -m alembic check`; `python -m alembic -n gateway check` | Both passed, no new upgrade operations |
| `git diff --check` | Passed |

Only the cache provider was disabled for Linux pytest to avoid bind-mount cache
permissions; no tests/markers were excluded. Both test databases were isolated in
a disposable PostgreSQL container, never shared/demo databases; the container
was removed after validation. Native Windows PostgreSQL remains unavailable under
the previously observed psycopg DLL application-control restriction, so database
and full-suite validation ran successfully in Linux. Remote CI, local Compose
smoke and real gateway validation were pending at this snapshot. The later
[Buyer W3/W5 evidence](#buyer-orders-and-delivery-evidence-nour-w3w5) covers the
fixture-based Seller ship and Buyer deliver lifecycle.

Final self-review inspected the actual tracked diff plus all three untracked
source/test files, route/policy metadata, exact response fields, validation,
fresh user/order lock order, all locked-stage denial events, conditional update,
rollback/audit timing, race synchronization and snapshot preservation. No blocker
found. OpenAPI semantic comparison confirms only the three affected statuses and
their obsolete 501 response entries changed. Existing inventory, product APIs,
checkout and shared Order serialization, Buyer routes, policy/audit helpers,
configuration, models/migrations and contracts have no implementation diff. All
16 unrelated lecture PDFs match their preservation hashes and remain untracked.
Delivery is authorized on `codex/roua-seller-orders`: stage only the eight intended
backend/test/documentation files, commit, push and open a PR targeting main.
Latest-head CI results will be reported in the PR/handoff. No merge or teammate
message is authorized. The independent review evidence above is user-reported;
it is distinct from author-executed validation.


### Account integration and review follow-up (November 22, 2026)

Merged the real coupon, inventory, product and shipping implementations from main.
Preview retains both 20/minute limits; checkout retains its per-Buyer limit.
No coupon routes remain in the stub registry. Preview is advisory and does not reserve.
Account review regressions reject malformed Unicode before hashing/database writes
and validate bounded bodies even without Content-Length (T07/T13/T14/T15/T17).
`tests/test_account_review_regressions.py`: 41 passed locally; this uses SQLite
and a fake gateway, not real gateway or PostgreSQL evidence. T27 acceptance was
not approved; verified-phone mitigation is being implemented separately.


### Verified-phone promotion evidence (T07, T15, T27)

The user chose SMS verification support rather than accepting T27's proposed
coursework-only residual. `marketplace/phone.py`, migration 0003, central auth.phone
and the checkout account settings implement password-authorized SMS challenges,
server-side approval/binding, session-version/expiry/replay checks and dual account/
phone/IP throttles. `services/coupons.py` gates quotes and snapshots HMAC identities
in CouponUse when COUPON_REQUIRE_VERIFIED_PHONE is enabled. Global and Buyer caps
are unchanged. Optional enforcement is explicit; default demo mode is not phone-gated.

`tests/test_phone_verification.py` covers input/role/CSRF/password rejection,
wrong/expired/revoked/replayed codes, phone change, provider failure/bindings,
configuration fail-closed behavior, IP-rotation throttling and two-account reuse.
Tests mock the provider: no actual SMS delivery or unique-person proof is claimed.
`test_accounts_sharing_a_verified_phone_race_for_only_one_redemption` adds real
PostgreSQL contention evidence using real inventory/coupons and only a fake gateway.
Record executed results below after validation. No independent diff reviewer has
been used in this chat. T27 still has multiple-number/recycling limitations; no
section 12B acceptance decision was silently recorded.

Threat-model review: the agreed PDF remains authoritative. Its historical snapshot
is superseded by actual real-module evidence above. T40's cross-database charge/
commit recovery remains a gateway/checkout integration gap; SMS cannot close it.
T41 self-suspension is already denied on this branch. The optional T42 suspended
Seller catalog recommendation and Seller-page stubs remain with their owners.
[Buyer W3/W5 evidence](#buyer-orders-and-delivery-evidence-nour-w3w5) records the
later Buyer orders implementation.


Executed validation for verified-phone support:

- `ruff check .` and `ruff format --check .`: passed.
- `node --test tests/account_ui.test.cjs`: 27 passed, including SMS form inputs/CSRF/reset.
- Focused product/shipping/phone follow-up on Windows: 266 passed.
- Account review/phone follow-up after rejecting NUL before database calls: 87 passed.
- Isolated PostgreSQL 17, Python 3.12, pinned requirements: 45 passed across phone
  verification and real coupon concurrency tests. Eight accounts sharing a verified
  phone produced one Paid redemption and seven 409 responses, one gateway call.
- `alembic upgrade head`, `alembic check`, `downgrade base`, `upgrade head`, `check`:
  passed against the isolated database. Marketplace and gateway histories remain separate.
- The first full Windows run exposed and led to correcting a merge-wiring mistake
  (product serializer) and oversized pytest parameter IDs; it is not a passing-full-suite
  claim. Latest-head GitHub CI provides the full Linux and Compose result.

No local real SMS was sent. No full real gateway, identity-proofing, independent AI
review, or project-wide all-threats-complete claim is made by these tests.


### November 23 review corrections: locked sessions and conflict recovery

Before correction, an independent connection could commit session_version revocation
after the HTTP guard and before Buyer locking; checkout still returned 201/Paid and
called the fake gateway once. `test_committed_session_revocation_after_guard_blocks_payment`
now requires 403, payment_attempted=false, zero gateway calls and no Order/Attempt.
The cases exercise version changes corresponding to logout, password and phone
updates. `test_absolute_session_expiry_during_checkout_is_denied_before_gateway`
checks expiry before Buyer locking and after loading products. Both locked entry
and the pre-dispatch point validate the signed session; denial is audited (T07/T16).

`test_session_changes_while_checkout_waits_on_postgres_locks_block_payment` forces
real PostgreSQL Buyer/product lock waits, then commits a version change or advances
the session clock. It must deny without charge/order/attempt or stock decrement.
Its execution result must be distinguished from the SQLite regressions below.

The browser previously kept a new key after a pre-charge 409 and blocked a corrected
cart. Service 409 errors now carry optional payment_attempted. Fresh stock/coupon
conflicts report false; existing-key/unresolved-attempt conflicts default true;
post-dispatch helper failures report true. The UI releases only a first confirmed
uncharged attempt. A previous uncertain payment keeps its key even after a later
409 false result. Tests cover both corrections and the recovery boundaries (T12/T40).

The agreed PDF now has a dated SMS/checkout addendum (pages 32-34). Original pages
1-31 were text-compared before/after appending and preserved. It models TB-SMS,
phone/HMAC/challenge data and provider processing, SMS-cost abuse, named controls
and limits without adding a competing register or accepting section 12B proposals.
T27 is partly mitigated and inactive until configured/live-tested; T40 remains open.
The review was in the author chat, not an independent separate AI assessment.

Executed local checks so far: `pytest -q tests/test_checkout_review_regressions.py
tests/test_checkout.py` -> 102 passed; `node --test tests/account_ui.test.cjs` ->
32 passed. No actual SMS or real gateway is used by these tests. Full/latest-head
CI and PostgreSQL results are recorded after completion, rather than inferred.

Account/contract/phone follow-up: `pytest -q tests/test_contract.py
tests/test_account_review_regressions.py tests/test_account_hardening.py
tests/test_phone_verification.py` -> 131 passed, 1 PostgreSQL skip on Windows.
The PostgreSQL lock-wait regressions execute in the CI postgres job; a skip here
is not claimed as their passing result.


### November 23 follow-up: guard rejection cart recovery

A product changed to Draft or deleted after the checkout page loaded produced a
pre-handler 403/422 without payment-phase information. The original review
reproduced both with zero gateway calls, yet the browser blocked a corrected cart.
The central guard now adds payment_attempted=false only to checkout authorization/
validation rejections. Other actions retain their envelopes. RBAC/P3 denial, audit
and the prohibition on calling the checkout handler remain intact (T03/T05/T12/T16).

`test_guard_rejections_allow_a_new_corrected_checkout` covers both DB changes,
zero orders/attempts/charges for the rejected request, denial audit and successful
fresh checkout of another product. Role-denial and non-checkout envelope tests
verify the scope. Four browser cases cover first-attempt correction and preservation
of an uncertain earlier attempt across later 403/422 false flags and reload.
No test infers that a current-request false flag clears a prior payment outcome.

`node --test tests/account_ui.test.cjs`: 36 passed. Focused Python checks
(`test_checkout_review_regressions`, `test_contract`, `test_policy`,
`test_authorization_routes`, `test_authorization_matrix`): 294 passed.
Final-head GitHub checks are reported in the PR. Existing latest-baseline CI be1e78f passed
quality, PostgreSQL (including the two session lock-wait regressions) and Compose:
https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/45077192643
That baseline run does not substitute for CI on the new guard correction.

## Section 2 merged-feature integration - November 23, 2026

Zakaria's follow-up changes only the central policy module and its evidence/tests.
The agreed v2 PDF remains the single threat register. See
SECTION2_INTEGRATION.md for T01-T07/T14/T16/T17/T25
traceability, safe input/metadata/configuration corrections and precise owner gaps.

New focused integration: 17 cases passed with actual account, Admin, product,
Finance/coupon, checkout and shipping handlers. Inventory/coupons are real; only
the checkout gateway is fake. Independent database reads verify committed business
events; original sentinel tests still prove only the gate. Dedicated PostgreSQL:
64 passed, including four real Seller lock-wait expiry/valid-control cases, after
both migration histories and schema checks. Browser controller: 36 passed.
Full-suite, separate review and latest-head CI evidence is maintained in
SECTION2_VALIDATION.md and the PR.

At this Section 2 snapshot, Joud's short-circuited session denials needed a final
denial audit, Mhamad's Finance-create path needed a fresh locked actor recheck,
and Nour's gateway/client and Buyer orders/delivery follow-ups were pending.
The [Buyer W3/W5 evidence](#buyer-orders-and-delivery-evidence-nour-w3w5)
supersedes this snapshot for Buyer orders. Do not use these results to close all
of T07/T16 or W4 real-gateway integration. The user chose to leave the section 12B
log access/retention decision open for the group.


### Joud Section 2 handoff: final account/session denial audit (T07/T16)

Baseline: main ce139c3 after Section 2 integration. Reproduction on the unchanged
baseline returned 403 for logout after a separate DB connection committed session
revocation between the gate and User lock, but emitted only an authorization allow.
The new regression failed because its required final denial was missing.

Production changes are limited to accounts.actor, the Admin operation recheck and
logout: a shared account helper retains valid_session, explicitly audits its
rejection, or delegates the final decision to central authorize. No unaudited
second check follows the central decision. Denials carry deciding policy/reason
and response-correlated request ID. Signed-session
binding, fresh locks, RBAC/ABAC, responses and existing commit/rollback remain intact.
Phone send/check inherit the common account actor helper; no provider is contacted.

`tests/test_account_denial_audit.py`: 27 rejected cases (nine real operations times
version revocation, suspension and expiry), plus nine valid controls and three cases expiring between explicit/central checks. Rejections
require an initial allow and exactly one final deny, 403, unchanged stored account
attributes apart from the independently committed revocation, zero success events,
no phone-provider calls and no raw credentials/phone/OTP values in the audit sink.
The initial focused run after the first correction: 36 passed locally on SQLite.
The final helper adds the between-check expiry cases; its latest results are
reported below and in the PR.

`tests/test_account_denial_audit_postgres.py`: 18 dedicated-PostgreSQL cases force
real User-lock waits across the same nine operations, then commit revocation or
reach exact absolute expiry. They assert the same audit/nonmutation guarantees.
Their execution results are established by latest-head CI, not inferred from SQLite
or a locally skipped database test. No new schema/migration is needed.

This completes Joud's logged-denial handoff. Finance locking, real gateway/
checkout integration and Seller pages remain separate owner work. Buyer orders and
delivery are covered by the [later W3/W5 evidence](#buyer-orders-and-delivery-evidence-nour-w3w5).
Log access/retention and section 12B decisions remain open for the team.
The author-chat review is not claimed as a separate independent AI diff review.

Final dedicated audit suite: 39 passed (27 rejection cases, nine valid controls,
three expiry-between-check cases). A focused accounts/Section 2 helper integration
run passed 77 tests before the three extra boundary cases were added. Lint and
format checks pass; latest-head CI provides the complete Linux/PostgreSQL/Compose
result for the follow-up PR. No schema, OpenAPI payload/status or risk decision
changes are introduced by this logging fix.

### Checkout recovery after a rolled-back charge (Abd Rahman, T12/T40, November 25, 2026)

**Finding (Nour's independent gateway review).** The `checkout_attempts` row that binds a
Buyer's client key to the request fingerprint was written inside the order transaction.
If the gateway committed a charge and the marketplace then rolled back, the binding was
lost. A modified checkout with the same key and the same amount could then receive the
original request's stored charge (same gateway key and request hash). Abuse sequence:
checkout K for items X → charge stored → marketplace rollback → POST with key K, items Y
at the same total → old code: Y paid with X's charge.

**Control.**

1. `marketplace/services/checkout.py::_reserve` commits the attempt row on its own, BEFORE
   any lock or gateway call. It refuses to commit if anything else is pending in the
   Session. `checkout` then locks the row `FOR UPDATE` (lock order: attempt → Buyer →
   products → coupon).
2. `_resolve_attempt`: same key + same fingerprint + no order RESUMES (the gateway returns
   its stored charge); a different fingerprint is 409 with `payment_attempted=true` and no
   gateway call.
3. A binding is never deleted. The first version released a new attempt after a
   pre-payment failure; the PR #15 independent review (M1) showed that a concurrent
   same-key request could already have been charged through it, so release was removed.
   Once a key is bound, the service sends `false` only for a retired attempt, together
   with the `checkout_retired` proof that the browser requires (see "Checkout attempt
   lease" below).
4. Defence in depth: `checkout_input.gateway_idempotency_key(buyer_id, key, fingerprint)`
   binds the gateway key to the exact request (CONTRACTS.md step 6).
5. A verified charge whose order rolls back is audited as `payment_unrecorded` with the
   charge ID, status and amount, for reconciliation (review S1).

No schema or migration change: the existing unique `(buyer_id, idempotency_key)` row is used.

**Tests.**

| Test | Layer | Proves |
| --- | --- | --- |
| `tests/test_checkout_recovery.py::test_binding_survives_the_rollback_unresolved` | SQLite HTTP | Binding committed, survives a post-charge rollback |
| `::test_unchanged_retry_completes_with_the_original_charge` | SQLite HTTP | Resume completes with the ORIGINAL charge ID; one charge; stock −1 once; later retry replays |
| `::test_modified_retry_cannot_reuse_the_original_charge` (address, card, items at the same total, quantity) | SQLite HTTP | Nour's scenario: 409, `payment_attempted=true`, zero extra gateway calls, no order |
| `::test_request_binding_is_committed_before_the_gateway_is_called` | SQLite file DB, separate connection | The committed binding is visible to another connection at charge time |
| `::test_pre_payment_failure_of_a_resumed_attempt_keeps_its_binding` | SQLite HTTP | A resumed attempt keeps its binding |
| `::test_pre_payment_failure_retires_the_key_for_good` | SQLite HTTP | Row kept; replaced on November 27: the key is retired, so a changed cart AND the same request later get `checkout_retired`; a new key works |
| `::test_retired_key_can_never_be_charged` | SQLite HTTP | Replaces the M1 resumer sequence: after the creator's pre-payment failure no request can charge under the key |
| `::test_lost_binding_still_cannot_reuse_the_original_charge` | SQLite HTTP | Step 6 defence: even with the row deleted, a different cart gets a NEW charge |
| `::test_post_charge_rollback_is_audited_for_reconciliation` | SQLite HTTP | `payment_unrecorded` names the exact charge, status and amount; no address |
| `tests/test_checkout_review_regressions.py::test_unchanged_retry_of_an_unresolved_attempt_resumes_it` | SQLite HTTP | Unresolved + unchanged request resumes |
| `tests/test_checkout_postgres.py::test_concurrent_retries_of_a_charged_but_rolled_back_checkout_create_one_order` | PostgreSQL threads | Two simultaneous resumes: one 201, one 200, one charge, stock 49 |
| `tests/test_checkout_postgres.py::test_modified_retry_after_a_rolled_back_charge_is_refused_on_postgres` | PostgreSQL | Nour's scenario on PostgreSQL |
| `tests/test_checkout_money_and_input.py::test_gateway_key_is_bound_to_the_exact_checkout_request` | Unit | Gateway key differs for any request change |

**Updated expectations.** Tests that asserted the attempt row disappears now assert it is
kept, because the binding is never deleted. After a post-charge rollback:
`test_checkout.py::test_unverifiable_gateway_result_never_creates_an_order`,
`::test_failure_after_real_inventory_decrement_rolls_back_checkout` and
`test_checkout_review_regressions.py::test_post_charge_conflict_preserves_uncertainty_and_rolls_back`.
After a pre-payment failure inside checkout:
`test_checkout_review_regressions.py::test_committed_session_revocation_after_guard_blocks_payment`,
`::test_absolute_session_expiry_during_checkout_is_denied_before_gateway`,
`::test_definitive_new_attempt_conflicts_report_no_payment`,
`test_checkout.py::test_helper_that_commits_is_detected_and_no_order_is_created`,
`::test_helper_that_swallows_the_refusal_still_aborts_checkout` and
`test_checkout_postgres.py::test_session_changes_while_checkout_waits_on_postgres_locks_block_payment`.
All still require 403/409, `payment_attempted=false`, zero gateway calls and no order.
Guard rejections (before checkout runs) still create no row. The "pending" case of
`::test_reused_or_unresolved_keys_never_report_safe_to_discard` binds the unresolved attempt
to a different request, since an unchanged request correctly resumes.

**Executed results.** First PR #15 head: `python -m pytest -m "not postgres"` → 1140 passed,
84 deselected (Windows, Python 3.12.6). CI quality, postgres and compose-smoke passed on
push and pull_request. The postgres job sets `TEST_DATABASE_URL`, so PostgreSQL tests run
there rather than skip. The review-fix commit must be re-run the same way; record its
results in the PR.

**Limits.**
- The gateway is still the test-only FakeGateway, which stores charges by key and request
  hash exactly as CONTRACTS.md requires of Nour's gateway. W2/W4 must be repeated with
  the real client and persistent gateway.
- A charge followed by a marketplace failure that is never retried remains a charge
  without an order (T40). `payment_unrecorded` identifies it; reconciliation itself is
  outside this project.
- If prices change before the unchanged retry, the gateway refuses the same key with a
  different amount (409), so the original charge also needs reconciliation.
- Bindings never expire, and a key that failed before payment stays bound to its request.
  The checkout page always uses a new key after an explicit `payment_attempted=false`.
- The creator/resumer interleaving is proven by a deterministic sequential test plus the
  PostgreSQL concurrent-resume test; no test forces the exact thread interleaving with
  events. Deadlock freedom against concurrent Admin suspension is argued from lock order,
  not tested.

### Checkout attempt lease and key retirement (Abd Rahman, T12/T40, November 27, 2026)

**Finding (Nour, cross-owner review of the gateway integration).** `payment_attempted=false`
described only the current request. Sequence: request R1 creates attempt K; a same-key
duplicate R2 resumes K first, is charged, then fails after the charge; R1 then stops before
dispatch and answers `false`. The checkout page trusts `false` on a first attempt,
discards K and pays again with a new key: two charges. The key may be released only if the
whole attempt can safely be retired.

**Control** (`marketplace/services/checkout.py`, migration
`0004_checkout_attempt_lease`).

1. `_reserve` writes `lease_expires_at = now + 60 s`. While the lease is valid only the
   creating request may act on the attempt (`_lock_resolved_attempt`). A duplicate rolls
   back, waits (polls up to 5 s), then replays the order, gets `checkout_retired`, or gets
   a retryable 409 `conflict` with `payment_attempted=true`. It never calls the gateway
   while the creator may still stop before payment.
2. If the lease-holding creator fails before dispatch with a domain error, `_retire`
   locks the row in a new transaction and requires no order and a still-valid lease. It
   then sets `retired_at` and commits. Only after that does the response say `false`. If
   retirement is not certain (expired lease or database error), the answer is `true`.
3. `_resolve_attempt` refuses a retired key first: 409 `checkout_retired`,
   `payment_attempted=false`, no gateway call, for the same or any changed request.
4. Any other creator failure (after dispatch, verification failure, helper error) clears
   the lease, so an unchanged retry resumes immediately and recovers the stored charge.
   Success clears it in the final commit. A creator that crashed stops blocking when
   the lease expires; resumers then report `true` whatever happens.
5. Bindings are still never deleted (review M1). The lease and retire writes touch only
   the attempt row and stay first in the lock order.

**Browser.** No change is required: the existing rule (discard only after an explicit
`false` on a first attempt) is now safe because `false` implies a retired key. Joud is
asked to confirm, and may additionally treat code `checkout_retired` on a retry as
"start a new checkout" (it also carries `false`).

**Tests.**

| Test | Layer | Proves |
| --- | --- | --- |
| `tests/test_checkout_recovery.py::test_duplicate_cannot_charge_while_the_creator_holds_the_attempt` | SQLite, duplicate in a second thread between binding and lock | Nour's scenario: duplicate 409 `true` with no gateway call; creator `false`; retry of the kept key → `checkout_retired`; zero charges |
| `::test_pre_payment_failure_retires_the_key_for_good` | SQLite HTTP | Retired row; changed cart and the same request both refused; a new key works |
| `::test_retired_key_can_never_be_charged` | SQLite HTTP | Delayed duplicate after retirement: no charge |
| `::test_creator_that_stopped_without_cleanup_blocks_resume_only_until_its_lease_ends` | SQLite HTTP | Live lease: retryable 409 `true`; expired lease: resume completes; success clears the lease |
| `::test_creator_after_a_takeover_never_claims_no_payment` | SQLite, duplicate thread | Review follow-up: a duplicate takes over an expired lease before the creator locks; the creator answers `true` and does not retire |
| `::test_takeover_between_rollback_and_retirement_keeps_the_charge_recoverable` | SQLite, duplicate thread inside `_retire` | Review sequence: the duplicate takes over, is charged and rolls back before the creator retires; the creator answers `true`; the kept key recovers the one charge |
| `::test_failed_retirement_answers_true_and_ends_the_lease` | SQLite HTTP | Failed retirement → `true` and an immediate resume |
| `::test_creator_failing_before_it_owns_the_attempt_releases_its_token` | SQLite HTTP | Second review Low 1: a creator that fails before owning releases its token; the retry resumes at once |
| `::test_live_lease_without_token_is_treated_as_held` | SQLite HTTP | Second review Low 2: a 0004-era row (live lease, no token) is held, then resumes after expiry |
| `::test_post_dispatch_failure_releases_the_lease_for_an_immediate_retry` | SQLite HTTP | Post-charge failure leaves the row resumable at once |
| `tests/test_checkout_postgres.py::test_duplicate_waiting_on_the_creator_never_charges_a_key_reported_unpaid` | PostgreSQL threads; waiter detected on the `checkout_attempts` FOR UPDATE query | The duplicate queues on the creator's row lock; creator stops before payment and retires; duplicate gets `checkout_retired`; zero gateway calls |
| `tests/test_checkout_postgres.py::test_attempt_lock_timeout_does_not_leak_to_product_locks` | PostgreSQL threads | Second review Low 3: after the bounded attempt lock, a product-lock wait longer than the limit still completes with 201 |
| `tests/test_checkout_postgres.py::test_duplicate_wait_on_a_busy_attempt_is_bounded` | PostgreSQL threads | Review follow-up: the creator holds the row beyond the wait limit; the duplicate gets 409 `true` in under 5 s; the creator then pays once and the duplicate replays |

Existing tests are unchanged apart from the two replaced rows above; post-charge recovery,
concurrent same-key replay and the session-revocation races keep their expectations.

**Executed results.** To be filled from the PR run: `python -m pytest -m "not postgres"`
locally and the three CI jobs (the postgres job runs the PostgreSQL race).

**Independent review of the lease (November 27) and follow-up (November 28, migration
`0005_checkout_lease_token`).** Verdict: merge after fixes, no code blocker. Joud's PR #19
merged the first lease commit and added the explicit `checkout_retired` proof plus
`POST /api/checkout/retire`; the remaining findings are resolved here:

| Finding | Resolution |
| --- | --- |
| Medium: guard/parser `false` is not key-wide | Resolved by PR #19: the browser releases a key only on the `checkout_retired` proof, never on `false` alone |
| Low: retirement depended on two clocks agreeing | Fixed: fencing token. A takeover clears `lease_token` in its own commit before any charge, and `_retire` requires the creator's token. The clock now affects liveness only |
| Low: the 5 s wait excluded the row-lock wait | Fixed: PostgreSQL `lock_timeout` on the attempt lock only, reset afterwards; PostgreSQL test |
| Low: tab stuck after a lost `false` | Resolved by PR #19 (`checkout_retired` code releases even an earlier uncertain attempt) |
| Low: failed retirement kept the lease | Fixed: the lease is released; tested |
| Low: "only commit" wording; downgrade note; PostgreSQL helper too broad | Fixed in CONTRACTS.md and migration 0005; precise `_wait_for_attempt_lock_waiter` added (the shared generic helper is kept for the retirement tests) |

**Second independent review (November 28, follow-up PR).** Verdict: nothing blocking.
It confirmed that the fencing token removes the clock from the safety argument: no false
or `checkout_retired` while a charge exists, no double charge, no lost recovery, and no
`lock_timeout` leak. It also confirmed that `accounts.js` releases a key only on the
`checkout_retired` proof. The four Low items are fixed in the same PR:

| Finding | Resolution |
| --- | --- |
| Low 1: a creator failing before it owns the row kept its token for 60 s | Fixed: `_release_unowned_token` releases it by key under a bounded lock; tested |
| Low 2: a live lease without a token counted as unheld during a 0004→0005 overlap | Fixed: held until the lease expires; tested; documented in migration 0005 |
| Low 3: the `lock_timeout` reset was untested | PostgreSQL test with a product-lock wait longer than the limit |
| Low 4: the takeover commit had no pending-change guard | Fixed: same guard as the binding commit |

**Executed results.** First follow-up head: `python -m pytest` → 1221 passed, 100 skipped
(Windows, Python 3.12.6); `alembic heads` → `0005_checkout_lease_token`; ruff clean. CI
quality, postgres and compose-smoke passed on push and pull_request. Second-review head:
see the PR.

**Final independent review (Nour's PR #17, real gateway, November 28).** It confirmed
that the original duplicate-charge issue is resolved with the real gateway. It raised two
items for checkout, both resolved in documentation:

| Finding | Resolution |
| --- | --- |
| Conditional mixed-version deployment risk | Deployment rule in README "Migrations", CONTRACTS.md and migration 0005: stop all pre-0005 workers before deploying 0005; preserve retirement tombstones. No shared live deployment exists; the project runs only local Compose (stop, migrate, start) |
| "5 s" wording conflated the attempt-row wait with the whole reservation | CONTRACTS.md and OpenAPI now state that the bound covers the attempt-row wait only; the binding INSERT may still wait briefly for a concurrent insert of the same key |

**Limits.** A duplicate that arrives while a live creator is still working gets a
retryable 409 after about 5 s of waiting for the attempt row. A creator process that
dies holds the key for up to 60 s. Mixed pre-0005/0005 workers are unsupported (see the
deployment rule).
Rows written between migrations 0004 and 0005 have no token; they are held while their
lease is live and resumable afterwards. Real-gateway evidence was added separately in PR #26 (see "W4 final verification"); the tests named here keep their original setup.

### T42 checkout protection for suspended Sellers (Abd Rahman, November 28, 2026)

**Decision.** The team mitigates T42 rather than accepting it. Roua hides suspended
Sellers' products from Buyer catalog, search and direct product access. Checkout is the
authoritative backstop.

**Control** (`marketplace/services/checkout.py`).

1. `_lock_buyer_and_sellers` reads the requested products' `seller_id` (fixed at product
   creation), then locks the Buyer and Seller user rows `FOR SHARE` in ascending user ID
   order, with `populate_existing`, before the product locks.
2. `_require_active_seller` runs after P3 and the one-seller check. It runs before stock
   checks, the coupon quote/redemption, the session recheck, the gateway call and order
   creation. A suspended (or missing) Seller raises `AuthorizationDenied` (existing 403).
   After the independent review this is classified as a business-state check like stock,
   not an authorization policy, so no invented "T42" policy is logged; the central guard
   and P3 log their own decisions.
3. The response is the existing checkout 403 `forbidden`. A creator that stops here
   retires its key (`payment_attempted=false` plus the `checkout_retired` proof). A
   resumed, possibly charged attempt keeps `payment_attempted=true` and its key.
4. Concurrency with the real Admin handler, which locks `{admin, target}` `FOR UPDATE` in
   ascending ID order and never locks products:
   - Suspension first: checkout's `FOR SHARE` waits for the Admin commit, then reads
     `suspended=true` and refuses.
   - Checkout first: the Admin waits until checkout ends, so that sale is ordered before
     the suspension, and every later checkout is refused.
   - No cycle is possible. Both sides take user rows in ascending order, and
     `staff_separation` keeps Admin rows disjoint from Buyer/Seller rows.
5. Transaction ownership, idempotency and payment binding are unchanged. The rejection
   rolls back the main transaction, so nothing is charged, decremented or redeemed.
6. Reactivation restores eligibility immediately, because nothing is stored. A key
   retired by the rejection stays retired, so the Buyer starts a new checkout.

**Tests.**

| Test | Layer | Proves |
| --- | --- | --- |
| `tests/test_checkout_seller_suspension.py::test_already_suspended_seller_is_rejected_before_any_side_effect` | SQLite HTTP | 403, `payment_attempted=false`; no charge, order, stock change or coupon use (holds whichever layer rejects) |
| `::test_cart_built_before_suspension_is_rejected_at_checkout` | SQLite HTTP | Page and coupon preview while active, suspension, then checkout: refused with no side effects |
| `::test_suspension_committed_after_the_route_gate_is_seen_on_the_locked_row` | SQLite, independent Admin commit after the guard | Checkout's own locked read refuses: 403, retirement proof, retired attempt, no invented policy audit (P3 logged allow), no side effects |
| `::test_reactivation_restores_eligibility_with_a_new_checkout` | SQLite HTTP | After reactivation the retired key stays closed; a new checkout succeeds |
| `::test_order_paid_before_suspension_is_never_charged_again` | SQLite HTTP | An earlier paid order is replayed (or refused by the guard), never re-charged; new purchases are refused |
| `::test_resumed_attempt_of_a_now_suspended_seller_keeps_recovery` | SQLite HTTP | A stored charge is not completed for a suspended Seller; `true`, no proof; recovered once after reactivation |
| `tests/test_checkout_postgres.py::test_t42_suspension_committed_while_checkout_waits_rejects_the_checkout` | PostgreSQL threads, lock waiter observed | Suspension first: checkout waits on the users-row lock (query-filtered waiter), then 403 with the retirement proof and a retired attempt; no charge, stock 50, coupon unused |
| `tests/test_checkout_postgres.py::test_t42_checkout_holding_the_seller_lock_completes_before_admin_suspension` | PostgreSQL threads, real Admin endpoint | Checkout first: the Admin waits on the users-row lock until checkout commits (201), then suspends (200); the next checkout is 403 |

**Executed results.** To be filled from the PR run (local suite and the three CI jobs).

**Limits.** While a checkout of a Seller's products is in flight, its `FOR SHARE` lock on
the Seller row delays that Seller's own row updates (password, logout, phone) and Admin
operations on them until checkout ends; the wait is bounded by the gateway call
(availability, not correctness). `test_order_paid_before_suspension_is_never_charged_again`
accepts 200 or 403 until Roua's guard change merges. The guard and catalog side is
Roua's change. Until it merges, the guard
allows these products and checkout refuses them. After it merges, a guard rejection
returns the guard's existing response. A charge stored before the suspension cannot
complete while the Seller stays suspended: it is reconciled or completed after
reactivation (T40). The real-gateway W4 run is in PR #26.

## Buyer orders and delivery evidence (Nour W3/W5)

This is the original feature and fixture-based delivery record. The
[final evidence index](#nour-final-submission-evidence) records the merge and
subsequent real-payment lifecycle.

November 25, 2026, on `nour/buyer-orders`. The three Buyer JSON operations and
`GET /orders` use their existing actions and Order schema. History filters by the
signed-in Buyer's ID in SQL, then sorts by ID and caps the result at 100. Detail
loads a Buyer-scoped row for central P1. The page renders historical item names,
prices, totals, address and tracking from order records. It derives the displayed
payment outcome from the contracted order status.

Delivery takes a refreshed User `FOR SHARE` lock before the refreshed Order
`FOR UPDATE` lock. Central `authorize` checks the signed session and current
P1/P4 rules after the lock waits. A conditional update changes only the status
from Shipped to Delivered. The typed audit event is emitted after commit with
actor, order, request ID and transition. The local page script submits the
CSRF-protected POST and updates the selected order after a successful response.

| V2 threat and acceptance | Request or sequence and safe result | Control and executed evidence |
| --- | --- | --- |
| T01/T06/T25, F2/F5, A17 | A second Buyer requests history, detail or delivery using another Buyer's order ID or forged role/owner values. History contains only owned orders. Foreign and missing order IDs share the same 403 with a P1 audit. Responses contain the contracted fields and exclude charge identifiers. | Buyer-scoped SQL and shared `order_json` in `buyer_order_routes.py`. HTTP/SQLite in `test_buyer_orders.py::test_history_filters_before_materialization_and_caps_at_100`, `::test_foreign_and_missing_orders_share_generic_p1_denial` and `::test_detail_and_delivery_preserve_snapshots_and_exclude_payment_fields`. Section 11 item 5 covered at the route layer. |
| T04/T16, F2/F3/F5/F8, A17 | Try to deliver Paid or Failed, repeat a shipment or delivery, or race two confirmations. Skipped/repeated requests get 403 with P4. The concurrent loser gets 403 and the winner preserves the tracking and totals and emits one committed event. | Central P4, refreshed row lock and conditional update. HTTP/SQLite in `test_seller_orders.py::test_real_seller_shipping_then_buyer_delivery` and `test_buyer_orders.py::test_delivery_refuses_skipped_or_repeated_transition`. Real PostgreSQL in `test_buyer_orders_postgres.py::test_concurrent_delivery_commits_once_and_audits_once`, with both requests observed in `pg_blocking_pids` and an independent reader at audit time. Section 11 item 7 covered at the route layer. |
| T05/T06/T07/T16, F2/F5/F8 | Anonymous or staff access is denied. A suspended or revoked cookie stops working. A request that was initially allowed is denied if the account role, suspension, version, order owner, order state or session expiry changes during a lock wait, with a final correlated denial. An exception from either policy fails closed. | Existing session and policy guard plus central reauthorization in the locked transaction. HTTP/SQLite in `test_buyer_orders.py::test_buyer_routes_require_buyer_authentication`, `::test_existing_buyer_session_is_rejected_after_account_change` and `::test_locked_policy_error_denies_without_delivery`. Real PostgreSQL in `test_buyer_orders_postgres.py::test_delivery_rechecks_actor_after_lock_wait` and `::test_delivery_rechecks_order_and_expiry_after_order_lock_wait`. Section 11 item 14 covered at the route layer. |
| T13/T14/T25/T26, F2, A18 | Omitted or invalid CSRF returns 400 with the order still Shipped. Forged fields, malformed JSON and oversized bodies are rejected. Stored markup in item names, address and tracking renders as text. Only Shipped cards offer confirmation. Pending, error and success feedback stays on the selected card. | Global CSRF and bounded request parsing, Jinja autoescaping and a local script that updates `textContent`. HTTP/rendered HTML in `test_buyer_orders.py::test_delivery_requires_valid_csrf`, `::test_delivery_rejects_uncontracted_body`, `::test_rendered_order_details_escape_stored_text_and_offer_shipped_delivery` and `::test_orders_page_handles_empty_history_and_safe_load_error`. Browser controller with DOM/HTTP doubles in `tests/buyer_orders_ui.test.cjs`. Section 11 item 13 covered at the route layer. |
| T04/T16, F5/F8 | A conditional write conflict or a failed commit rolls back without a delivery event. The PostgreSQL audit reader sees Delivered when the event is recorded. | Delivery transaction and typed post-commit audit. HTTP/SQLite in `test_buyer_orders.py::test_conditional_delivery_conflict_rolls_back` and `::test_delivery_commit_failure_rolls_back_without_success_audit`. Committed visibility verified in the PostgreSQL contention test. |

### Validation

Local validation used Python 3.13.2 from the worktree's `.venv` and portable Node
22.18.0. Before startup, the effective Compose config showed project
`eece503m-buyer-orders-pg`, images
`eece503m-buyer-orders-postgres:marketplace-17-alpine` and
`eece503m-buyer-orders-postgres:gateway-17-alpine`, loopback ports 55437 and
55438, and project-specific `marketplace-data` and `gateway-data` volumes.
Both test database URLs were set to the dedicated, migrated PostgreSQL 17.12
instances `marketplace_test` and `gateway_test`. After testing, both Buyer
database containers were stopped and their volumes retained. The existing
`eece503m-marketplace` project still had all four containers running.

| Executed command (PowerShell, worktree root) | Result |
| --- | --- |
| `.venv/Scripts/python.exe -m pip check` | No broken requirements |
| `.venv/Scripts/python.exe -m ruff check .` | Passed |
| `.venv/Scripts/python.exe -m ruff format --check .` | Passed |
| `git diff --check` | Passed |
| `.venv/Scripts/python.exe -m alembic upgrade head` and `.venv/Scripts/python.exe -m alembic -n gateway upgrade head` | Both histories migrated |
| `.venv/Scripts/python.exe -m alembic check` and `.venv/Scripts/python.exe -m alembic -n gateway check` | No new upgrade operations in either history |
| `.venv/Scripts/python.exe -m pytest -q --basetemp .venv/pytest-buyer-targeted tests/test_buyer_orders.py tests/test_buyer_orders_postgres.py tests/test_seller_orders.py tests/test_contract.py tests/test_http.py` | 148 passed, including all seven Buyer PostgreSQL cases |
| `.venv/Scripts/python.exe -m pytest --basetemp .venv/pytest-buyer-final --tb=short` | 1,245 passed, including all 89 PostgreSQL cases |
| `.venv/buyer-node/node.exe --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs` | 38 passed |

The first focused run used pytest's default Windows temp directory and hit an
access error there during fixture setup. The workspace-local `--basetemp` resolved
it. The first full run passed 1,243 tests with
`.venv/Scripts/python.exe -m pytest --basetemp .venv/pytest-buyer-full --tb=short`.
Self-review reproduced a form parsing edge case with
`.venv/Scripts/python.exe -m pytest -q --basetemp .venv/pytest-buyer-form-repro --tb=short 'tests/test_buyer_orders.py::test_delivery_rejects_uncontracted_body[form]'`
(one failed case). Flask-WTF had already parsed the form while checking CSRF.
Delivery now explicitly rejects form transports with 415 before taking write locks.
`.venv/Scripts/python.exe -m pytest -q --basetemp .venv/pytest-buyer-body tests/test_buyer_orders.py -k uncontracted_body`
passed all seven body-validation cases after the correction.

The lifecycle exercise starts with a persisted Paid fixture, then calls the
real Seller ship and Buyer deliver handlers. Real payment end-to-end evidence,
W1/W2 integration and A13/T12/T40 recovery remain open on this branch. Recovery
is deferred for coordination with Abd Rahman. Python 3.12 CI and Compose smoke
remain pending for the eventual PR.
The stdout audit sink has a crash window after commit. Log access and retention
are section 12B team decisions.

### Separate independent W3/W5 review

On November 25, 2026, Nour reported that the separate W3/W5 reviewer found no
blocking security or integration findings and judged the feature ready for PR
submission subject to CI. The reviewer reported 1,156 non-PostgreSQL Python
tests and 38 Node tests passed, along with Ruff lint, formatting, dependency
checks and `git diff --check`. The reviewer inspected the PostgreSQL tests
and Compose smoke workflow. Independent execution was limited to the reported
non-PostgreSQL Python, Node, Ruff, dependency and diff checks. Reviewer identity,
tool/model and exact commands were unrecorded. The local validation above and
the author follow-up table below record author-executed checks.

1. **Low severity, stale Buyer stub references.** Historical Seller and Section 2
   evidence now points to the current W3/W5 evidence. A13/T12/T40 checkout
   recovery remains deferred for coordination with Abd Rahman.
2. **Low severity, collapsed display whitespace.** Buyer order shipping
   addresses and tracking numbers now use scoped `white-space: pre-wrap`.
   `test_rendered_order_details_escape_stored_text_and_offer_shipped_delivery`
   verifies line breaks and repeated spaces in the escaped output and the
   stylesheet rule for those values.

| Author-executed follow-up command | Result |
| --- | --- |
| `.venv/Scripts/python.exe -m pytest -q --basetemp .venv/pytest-buyer-review tests/test_buyer_orders.py tests/test_contract.py tests/test_seller_orders.py::test_real_seller_shipping_then_buyer_delivery tests/test_section2_real_features.py` | 38 passed |
| `.venv/buyer-node/node.exe --test tests/buyer_orders_ui.test.cjs` | 2 passed |
| `.venv/Scripts/python.exe -m ruff check .` and `.venv/Scripts/python.exe -m ruff format --check .` | Passed |
| `git diff --check` | Passed |

On November 25, 2026, the separate Codex reviewer `w3w5_followup_review`
inspected the actual follow-up diff and relevant contract, policy, OpenAPI and
threat-model evidence. It confirmed both low-severity fixes and
found no blockers. The reviewer flagged ambiguous wording about independent
PostgreSQL and Compose execution. The review record above now states the scope
explicitly.

| Independently executed follow-up command | Result |
| --- | --- |
| `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp .venv/pytest-buyer-independent-review tests/test_buyer_orders.py::test_rendered_order_details_escape_stored_text_and_offer_shipped_delivery tests/test_contract.py tests/test_seller_orders.py::test_real_seller_shipping_then_buyer_delivery` | 8 passed |
| `.venv/Scripts/python.exe -m ruff check --no-cache .` and `.venv/Scripts/python.exe -m ruff format --check --no-cache .` | Passed |
| `git diff --check` | Passed |


## Joud checkout key retention evidence (November 27, 2026)

Branch: `joud/checkout-recovery-safety`, based on updated `main` at `84bd1fe`.
This entry supersedes all earlier statements in this file that the browser releases
an attempt after a first rejection or `payment_attempted=false`.

| Threat / finding | Abuse sequence and safe outcome | Control and named verification | Evidence layer / limit |
| --- | --- | --- | --- |
| T12/T40, concurrent peer charge | A same-key peer has charged while this browser receives its first 403/409/422 with `payment_attempted=false`. Keep the key; block changed input; reload and retry the original request. | `marketplace/assets/accounts.js`, `pay`; `tests/account_ui.test.cjs`: `first HTTP ... with payment_attempted=false cannot retire a peer's charged attempt` (400/401/403/409/422/429/501/502/500), `pre-charge rejection HTTP ... on an uncertain retry retains the original key`, `local validation before dispatch permits correction without saving an attempt` | Node DOM/HTTP doubles verify browser behavior. No actual gateway charge or concurrent backend execution is claimed. |
| T40, L1 recovery guidance | Payment was approved but its order rolled back; a changed price prevents completion. Offer a direct My orders link and explain reconciliation; do not suggest an empty order list proves no charge. | `marketplace/templates/checkout.html`; `tests/test_accounts.py::test_pages_assets_and_checkout_filtering`; existing controller tests `an unresolved attempt cannot be cleared by the new-order handler`, `a confirmed order survives reload and only an explicit new purchase clears it` | An unresolved attempt cannot safely start a new checkout with the current API. Operator reconciliation and server-backed attempt retirement remain outside this UI change. |

L2 inspection: Joud's `accounts.locked_user`, Admin `operation`, and `auth.logout`
lock only User rows, then update account fields. No product lock follows, so the
reported user/product foreign-key lock cycle is absent from these handlers. No
lock mode was changed and no PostgreSQL deadlock test is claimed. Product handlers
and T42 remain Roua/Abd Rahman's work.

Validation: `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs`
**44 passed**. `python -m ruff check .` and
`python -m ruff format --check .` passed (96 files); `git diff --check` passed.
`python -m pytest` could not collect: the system Python 3.11 lacks `flask_login`.
An ignored `.local/checkout-tests` Python 3.12 environment was created, but Windows
Application Control blocked its interpreter (error 4551). Installing the pinned
requirements in a separate ignored Python 3.11 environment failed because
`deprecated==3.0.1` requires Python >=3.12. No dependencies or system policies were
changed to bypass these requirements. The T41 and checkout-rendering Python tests
were inspected but were **not executed in this session**. Full Python/CI verification
remains pending; no PostgreSQL or live gateway result is claimed.
Separate AI diff review and latest-head CI are still required before merge; neither
has been performed or claimed in this session. No teammate message was sent.


## T41 Admin self-suspension decision (Joud, November 27, 2026)

Decision: **mitigated**, adopting recommendation C1 to prevent the sole Admin
from locking themselves out. The existing `marketplace/accounts.py::operation`
rejects self-suspension with 409 and emits one denial without changing suspension
or session version. Named regression:
`tests/test_account_hardening.py::test_admin_self_suspension_is_rejected_without_revoking_the_session`.
The test was inspected but not rerun in this session because local Python test
execution is blocked; current verification limits are recorded in the checkout
recovery evidence below. This records the existing control, not a new handler change.


## PR #19 review fix: correct invalid checkouts after durable retirement

November 27, 2026. Supersedes the earlier key-retention-only limitation for
**server-confirmed retired** attempts. PR #19 depends on Abd Rahman's PR #18
(`8136c69`, creator lease and `retired_at` tombstone). The owner's branch is merged
into this feature branch for integration; it has not been merged into main by this
session. This preserves his migration `0004_checkout_attempt_lease` after
`0003_verified_phone`. No competing retirement endpoint/migration is shipped.

T12/T40 abuse sequence: submit EXPIRED10, receive a pre-payment 422, remove the
coupon and pay again. `marketplace.services.checkout` attaches `checkout_retired`
only after successful `_retire`, or when it reads an already retired attempt.
`checkout_routes` exposes the proof in error details. `accounts.js` clears local
recovery only on boolean `checkout_retired: true` or 409 code `checkout_retired`.
`payment_attempted=false` alone remains insufficient. The retired key cannot ever
charge, including delayed duplicates. A confirmed retirement can safely resolve
an earlier uncertain browser attempt. Failed retirement, guard/parser rejections,
lease expiry and potentially charged attempts retain their keys. No refunds or
automatic resolution of paid-but-unrecorded permanent failures are claimed.

Named backend regressions in `tests/test_checkout_retirement_ui_contract.py`:
- `test_expired_coupon_returns_retirement_proof_and_corrected_cart_succeeds`:
  persisted retirement, zero charges before correction, delayed old key refused,
  fresh corrected request completes with one charge.
- `test_guard_rejection_does_not_claim_whole_key_retirement`: request-local false
  carries no retirement proof.
- `test_failed_retirement_cannot_release_the_ui_key`: persistence failure fails
  closed and carries no retirement proof.

Browser regressions in `tests/account_ui.test.cjs` cover corrected requests after
403/409/422 permanent retirement, uncertain-to-retired recovery, absent/string/
false flags, and failure to clear local storage. DOM/HTTP doubles establish UI
behavior; the backend regressions use real SQLite and a contract FakeGateway.

Final-owner-based verification (Python 3.12.16 in the isolated
`eece503m-joud-checkout-tests:local` Docker image):
- `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs`: **54 passed**.
- Dedicated PostgreSQL databases: marketplace `alembic upgrade head`, `alembic check`,
  downgrade to `0003_verified_phone`, upgrade head; gateway upgrade/check: **passed**.
- `python -m pytest -q -m postgres`: **92 passed, 1177 deselected**, including
  `test_duplicate_waiting_on_the_creator_never_charges_a_key_reported_unpaid`.
  Real inventory/coupons and PostgreSQL locks; gateway remains the contract fake.
- `python -m ruff check .`, `python -m ruff format --check .` (98 files), and
  `git diff --check`: **passed**.
- `python -m pytest -q`: **1177 passed, 92 skipped** (454.74 s). All skips
  are PostgreSQL tests, executed separately above with **92 passed**. This includes
  `test_admin_self_suspension_is_rejected_without_revoking_the_session` (T41).
- Final `tests/test_checkout_retirement_ui_contract.py` + `tests/test_contract.py`
  rerun after contract wording updates: **9 passed**.
- Local coupon-format/address-control checks reject malformed input before saving
  or dispatching a key; both correction paths have passing browser regressions.

The earlier Windows interpreter limitation was worked around using Docker without
changing Windows Application Control or pinned dependencies. T41 is included in
the full-suite verification. Prototype results from a discarded alternative are
not evidence for this implementation. Separate independent review and latest-head
CI remain required; this session's review is a self-review. No direct teammate
message was sent; PR #18/#19 carry the checkout/gateway-owner handoff.


## PR #19 second-review fix: close keys rejected before checkout (T12/T40)

November 27, 2026. The review reproduced a product becoming Draft after the page
loaded: central P3 returned 403 before reservation, leaving zero attempts/charges
but a browser key that could not be corrected. This follow-up adds
`POST /api/checkout/retire` and Change this checkout. It supersedes earlier claims
that no separate key-closure operation exists. It preserves PR #18's creator lease
and retirement columns; no new migration is added.

The Buyer-only `checkout.retire` action is configured centrally. The endpoint
accepts only a key, scopes it to the authenticated Buyer, rechecks the locked
actor's session and authorization, and commits a permanent missing-key tombstone
or confirms a retirement already on record. Any other existing attempt returns
409 (including active/expired leases, legacy unknown state, rollback after charge,
and completed orders). No product checks are bypassed in normal checkout. An
insert conflict rolls back before acquiring the winning attempt lock. The UI
clears recovery only after boolean `checkout_retired: true`; failed/lost/malformed
responses retain the key and original request. The operation cannot charge and
never deletes bindings. Missing-key safety relies on the durable binding invariant
that checkout reserves a key before any gateway call.

Named evidence:
- `tests/test_checkout_retirement_ui_contract.py`:
  `test_guard_rejected_checkout_can_be_retired_without_product_authorization`
  verifies 403, durable tombstone, idempotent confirmation, a delayed old request
  refused after republication, and a corrected new request producing one charge.
  Other cases cover unknown/live/completed/charged attempts, buyer scoping, strict
  input, Buyer-only access, CSRF, commit failure, and account limits across IPs.
- `tests/test_checkout_retirement_postgres.py`:
  `test_missing_key_retirement_races_checkout_without_losing_a_charge` (3 runs),
  `test_retirement_waiting_on_a_charged_peer_never_reports_success` (commit/rollback),
  and `test_retirement_rechecks_actor_after_waiting_on_postgres` (role/version).
  Real PostgreSQL locks/connections, real inventory/coupons, test-only FakeGateway.
- `tests/account_ui.test.cjs`: guard rejection followed by explicit key closure
  and a changed purchase; refused/malformed confirmation survives reload; Pay and
  repeated closure clicks are serialized. DOM/HTTP doubles only.

Checks for this follow-up:
- `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs`: **60 passed**.
- PostgreSQL `python -m pytest -q -m postgres`: **99 passed, 1196 deselected**.
- Marketplace/gateway Alembic upgrade/check and marketplace downgrade to
  `0003_verified_phone` then upgrade: **passed** on disposable test databases.
- Ruff lint, formatting (99 files) and `git diff --check`: **passed**.
- Full `python -m pytest -q` in the isolated Python 3.12.16 test container:
  **1196 passed, 99 skipped** (465.96 s). Those 99 PostgreSQL tests were executed
  separately above with **99 passed**. No failing or unexplained skipped checks.
  The same final backend and route implementation was used for both runs.

This is a self-reviewed fix, not a separate independent review. Draft PR #19 still
depends on PR #18, latest-head CI and a separate review. The added route/action and
use of the owner's existing retirement mechanism are documented in the PR for
Abd Rahman/Nour; no direct teammate message is claimed. Paid-but-unrecorded
permanent failures remain reconciliation cases, not safely closable unused keys.

## Joud: validate successful checkout order fields (November 28, 2026)

T12/T40, browser checkout/recovery: `marketplace/assets/accounts.js` now validates
all persisted/displayed order fields before saving completion. A malformed HTTP
success cannot enable New order or discard the original key/request. The same
validation rejects damaged saved summaries before permitting another payment.
Allowed statuses include Shipped/Delivered because a replay may return a later
order state. UUIDs and integer-cent bounds follow existing contracts.

`tests/account_ui.test.cjs` covers missing/null/array orders; missing/invalid IDs,
statuses and amounts; unchanged-key retry across reload; changed-cart blocking;
valid statuses with zero/maximum totals; and malformed saved summaries.
These are DOM/HTTP doubles, not real gateway or PostgreSQL evidence.

Executed on this branch:
- `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs`: 88 passed.
- `python -m ruff check .`: passed.
- `python -m ruff format --check .`: passed (99 files).
- `python -m pytest -q`: could not collect: host Python lacks `flask_login`.
  No Windows Python executable exists in the repository's `.venv`; Docker daemon
  access is unavailable in this sandbox. Full backend/CI validation remains pending.

Self-reviewed against the response schema and recovery controls. A separate
independent review has not been performed for this follow-up. This is Joud's UI
follow-up only; the mixed-version worker rollout and reservation-wait wording
remain with the checkout owner. No new real-gateway/concurrency claim is made.

## Seller pages and escaping evidence (Roua W5)

Implemented on `codex/roua-seller-ui`, November 27, 2026; not yet merged.
`marketplace/seller_pages.py` replaces GET `/seller` and `/seller/orders`,
with Jinja templates and a local `marketplace/assets/seller.js` controller.
The pages support draft creation, product editing, publishing, order details,
and Paid-to-Shipped confirmation with tracking. Existing product/shipping JSON
handlers retain all writes, actor/session/resource locks, policy checks and commits.
No model, migration, policy grant, checkout helper or payment protocol changes.
OpenAPI marks both pages and the new public static asset implemented.

| Threat / abuse | Control and named evidence | Layer and expected outcome |
| --- | --- | --- |
| T01/T06/T25: forge seller_id/limit or read another Seller's rows | `test_seller_pages_filter_owners_before_limit_and_materialization`; `test_seller_orders_escape_historical_items_addresses_and_tracking` | Real Flask/SQLite: SQL filters by session owner before ID sorting/100 cap; observes ORM materialization and excludes foreign rows. Historical item names, totals, addresses and tracking are displayed, without extra Buyer contact/payment data. |
| T02/T04/T05: unverified publish, ship wrong state, change grants | `test_unverified_drafts_and_action_hints_use_central_configuration`; `test_seller_orders_escape_historical_items_addresses_and_tracking`; `test_rendered_form_targets_and_tokens_drive_real_product_and_shipping_handlers` | Action hints come from central authorize, not a copied permission matrix. Unverified Seller gets draft create/edit, no publish; shipping form only when central P1/P4 permit. A second actual ship is 403. Existing backend verification/state tests remain in place. |
| T05/T07: wrong role, revoked session or suspended actor opens Seller pages | `test_seller_pages_require_seller_role`; `test_seller_pages_recheck_existing_sessions` | Real session/policy stack: visitor 401; Buyer/staff 403; revoked/suspended session 401; removed Seller role 403. |
| T13: missing CSRF or use rendered token | `test_empty_states_navigation_asset_and_csrf_stay_available`; `test_rendered_form_targets_and_tokens_drive_real_product_and_shipping_handlers`; JS exact-request test | Missing token remains 400. Rendered token authorizes actual JSON handlers. Browser sends same-origin cookies and X-CSRFToken; publishing has no body. No form writes before JS initializes. |
| T14/W5: stored script, attribute and textarea breakout | `test_seller_product_page_escapes_stored_text_in_display_and_form_attributes`; `test_seller_orders_escape_historical_items_addresses_and_tracking` | One named test per new page. Stored product name/description and historical item/address/tracking payloads appear as text. Parsed HTML has no injected script/img/event attributes. CSP remains unchanged, with no unsafe-inline. |
| T14/T16: SQL/error details and hostile API error text | `test_page_load_failure_has_safe_reload_and_no_mutation_controls`; JS expired-session/conflict test | Safe reload message on list failure; no DB exception details. Browser uses fixed feedback text and textContent, never error HTML. Central authorization/audit and existing post-commit operation events remain in the reused handlers. |
| T19: decimal conversion/limits; duplicate or uncertain writes | JS exact-cents, invalid-field, serialization and uncertain-write tests | USD decimal digits become integer cents, including $0.01, $1.15 and the maximum. Fractional stock, exponent notation and overflow are rejected before fetch. One in-flight mutation per page; uncertain results require reload/inspection, with no automatic creation retry. |

Executed checks on Windows, using the repository `.venv` (Python 3.13.9,
Node 22.20.0; CI separately targets Python 3.12):

- `.venv/Scripts/python.exe -m pytest tests/test_seller_pages.py -q`: **23 passed** (final focused run).
- `.venv/Scripts/python.exe -m pytest tests/test_product_api.py tests/test_seller_orders.py tests/test_contract.py -q`: **233 passed**.
- `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs`: **67 passed**, including seven Seller controller tests.
- `.venv/Scripts/python.exe -m ruff check .`: **passed**.
- `.venv/Scripts/python.exe -m ruff format --check .`: **passed**.
- `git diff --check`: **passed**.
- Full `.venv/Scripts/python.exe -m pytest`: **1218 passed, 99 skipped** in 514.30 seconds. All skips require dedicated PostgreSQL databases. This run collected before the additional rendered-form integration test was added; the final 23-test Seller-page run above includes that new test. No application code changed after the full run started.

Limits: order tests start from historical fixtures and do not demonstrate a gateway
charge or end-to-end checkout. This change does not alter transactions/migrations;
no new PostgreSQL concurrency claim is made. Browser visual verification was
attempted against a temporary, isolated in-memory preview: the browser host was
unavailable and native fallback stopped because the tool could not determine the
browser URL confidently. No visual/manual walkthrough is claimed. Forms require
JavaScript; both lists retain the agreed 100-row limit. Absolute stock edits retain
the existing backend contract and can replace stock changed by sales; the UI warns
the Seller to refresh before editing. T42 and real-module W4 attacks remain with
Roua/Abd Rahman as separate work. Self-review checked the actual diff and new files
against contracts: exact mutation fields, existing endpoint actions, escaped output,
SQL owner filtering, cents bounds, session/CSRF behavior and untouched backend
transaction boundaries. This was the author's initial evidence; the independent
review follow-up below supersedes its review/check status. No direct teammate
message or risk acceptance is claimed.

## Seller UI independent review follow-up

November 27, 2026: Codex reviewed the pre-existing complete patch and actual tracked
and new files against the assignment/contracts/security baseline in a separate
user-requested review session. Review record includes scope,
severity, original file/line references, reproduction, suggested/applied corrections
and remaining limits. No second reviewer of the corrections is claimed.

- **Medium, fixed (T09/T19/T20):** name-only product edits sent stale stock/price
  fields. The controller now PATCHes only deliberately changed fields and avoids
  no-op writes; existing backend partial-update and absolute-stock contracts remain.
  Two new controller regressions fail with the original patch's controller
  (**7 passed, 2 failed**) and pass with the correction. The rendered-form HTTP test
  also commits a stock change after page load and proves a name-only edit preserves it.
- **Low, fixed:** the two Seller-page 500 responses now document their actual HTML
  fallback alongside JSON. The safe-load-failure test checks both MIME contracts.
- `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs`:
  **69 passed, 0 skipped**, including nine Seller tests, after corrections.
- `.venv/Scripts/python.exe -m ruff check .` and
  `.venv/Scripts/python.exe -m ruff format --check .`: **passed** after corrections.
- `git diff --check`: **passed** after corrections.

- `.venv/Scripts/python.exe -m pytest tests/test_seller_pages.py tests/test_product_api.py tests/test_seller_orders.py tests/test_contract.py -q`:
  **256 passed** after corrections, including the final rendered-form stock and
  HTML error media-type assertions.

- Full `.venv/Scripts/python.exe -m pytest`: **1219 passed, 99 skipped** in
  592.18 seconds. Skips require dedicated PostgreSQL databases. This run collected
  before the review added assertions to the existing rendered-form/error tests;
  the final 256-pass focused run above executes those assertions. Application
  Python code is unchanged by the review fixes.
- GitHub PR #20 [CI run 46040697219](https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/46040697219)
  on implementation head `1c55e98da5d0bd1479ce61ce69bed95e9344d1d9`:
  **quality, postgres and compose-smoke passed**. Job logs show **1219 passed,
  99 deselected** for quality and **99 passed, 1219 deselected** for PostgreSQL;
  both migration drift checks and downgrade/upgrade passed. These are separate
  from local PostgreSQL skips.

The latest evidence-only commit's CI results are linked from
[PR #20](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/20);
the preceding run is evidence only for its named implementation head.
User visual checking remains pending. T42 and
real-gateway W4/T40 work remain outside this UI review. The PR handoff identifies
the shared CI/catalog wiring for Zakaria and account-settings link for Joud; no
direct message to either owner is claimed. No transaction or migration changes.


## Souq presentation preservation evidence (November 28, 2026)

`ui/souq-redesign` is a local presentation-only proposal on PR #20's merged base.
SOUQ_REDESIGN.md records baseline/after results, full file inventory,
form/controller preservation, original art provenance and explicit manual-browser limits.
`tests/test_souq_presentation.py` compares 21 pre-redesign role/page inventories and
checks safe search/art; `tests/souq_theme.test.cjs` checks theme persistence, system
preference, blocked storage, accessibility labels, no API calls and duplicate-load safety.
Existing T01/T02/T04/T05/T06/T07/T13/T14/T19/T25 tests remain in place. The sole existing
assertion adjustment enumerates the additional existing same-origin script URL while
retaining exact rejection of injected scripts. No T42 decision or W4/payment claim is made.
Branding and bundled illustrations remain provisional pending the team's decision.


### Souq independent-review corrections (November 28, 2026)

F01-F05 are corrected: meaningful homepage smoke markers, locally bundled Bootstrap
5.3.8 before Souq CSS, persistent mobile link names, escaped readable search feedback,
and server-confirmed delivery badge synchronization. No application route, API contract,
security configuration, business logic or model/migration changed. New form-ancestry,
framework-serving and accessibility-name checks complement the original inventories.
Current execution: 1251 Python passes/99 dedicated-DB skips on Windows; all 99 PostgreSQL
cases passed separately in disposable Linux databases (1251 deselected), with both migration
upgrade/drift and downgrade/upgrade checks. JavaScript: 74 passed. Documented Compose startup
and the complete smoke script passed. Final CSS HTTP response matched the working bundle
with unchanged CSP. F06 remains the permitted favicon-serving limitation; F07 manual
rendering/visual acceptance is unverified because browser access is unavailable. See
SOUQ_REDESIGN.md for exact commands, files and evidence distinctions.
No remote CI, commit, push, publication, PR or merge is claimed.


### Account settings separation (user-requested)

`GET /account` with central `account.page` replaces the settings area formerly on
checkout, preserving Buyer/Seller scope and all mutation API contracts. Tests in
`test_account_page.py` cover visitor/staff denial, both Seller states, suspension,
revocation, DB role removal, CSRF and password-session behavior. Existing flat
inventories compare `/checkout` plus `/account` against the original checkout so
no account control is dropped; form-ancestry tests use the page that now owns each
form. Navigation and seller-application links point to the new route. T05/T06/T07/
T13/T14 coverage remains; no checkout, stock, coupon or gateway service changes.
Current validation is recorded in SOUQ_REDESIGN.md.


### Browser sign-in landing correction

At the user's request, successful HTML POST `/login` redirects to the Souq storefront
at `/`, rather than the JSON profile endpoint. The bootstrap-restricted Admin still
lands on permitted `/api/auth/me`; JSON login and all credential/session/CSRF/rate-limit
and audit behavior are unchanged. HTTP tests cover Buyer, both Seller states, Finance,
and bootstrap Admin, including ignored untrusted `next` parameters. The targeted HTTP
and contract run passed 42 tests. After documented Compose rebuild, a real form POST
with the seeded Buyer and hidden CSRF returned 302 Location `/`, followed by 200 HTML
for the signed-in Souq homepage. Full-suite results are recorded in SOUQ_REDESIGN.md.


## Souq integration with main PRs #21-#23 (November 28, 2026)

The user authorized a local commit/backup and merge of latest main into the Souq
branch, with no push. Redesign `c887651` is backed up on
`backup/souq-redesign-before-main-20261128`; merge `32d85b4` incorporates main
`a08612e`. The only conflict was STATUS.md append content; both sections were
retained. The functional account-controller prefix equals main and the Souq theme
suffix equals the reviewed redesign. Templates/CSS/assets are unchanged from the
reviewed redesign; checkout services/models/migrations/tests equal main.

Current validation: `.venv/Scripts/python.exe -m pytest`: **1279 passed, 101 skipped**,
no failures/errors, 814.41s. All 101 dedicated-PostgreSQL cases passed separately
with 1279 deselected in disposable Linux Python 3.12/PostgreSQL databases, including
both Alembic upgrade/drift and downgrade/upgrade cycles. The four-file Node suite
passed **102 tests**. Ruff lint/format, CSS freshness, whitespace, Compose rebuild
and complete smoke passed. The old marketplace worker was stopped before migration
0005/startup; existing volumes and retired-key tombstones were preserved.

T05/T06/T07/T13/T14 presentation/account preservation and main's T12/T40 fencing,
response-validation and recovery controls are retained. No real-gateway, T40 closure,
T42 decision, rendered-browser acceptance or remote-CI claim is made. This is
integration self-review; a separate review of the merged diff and latest-head CI
remain before self-merge. Exact commands, imported commits and limits are in the
local integration section of SOUQ_REDESIGN.md. Lecture slides and ignored local QA
files remain excluded; no push or merge of the redesign into main occurred.


## Storefront polish evidence (November 28, 2026)

Scope: pure-white light background, customer-facing navigation/copy, and auth
tagline spacing. No endpoint implementation or x-status change. T05/T13/T14 and
T12/T40 controls are preserved; this is presentation evidence, not new security
closure or real-gateway/concurrency evidence. Form/CSRF attributes, escaped search,
staff documentation access, API availability and durable payment recovery remain.

- `.venv/Scripts/python.exe -m pytest tests/test_souq_presentation.py tests/test_souq_review_corrections.py tests/test_account_page.py -q`: 48 passed on the isolated UI work.
- Four-file Node controller/theme suite: 102 passed.
- Ruff lint/format and CSS bundle verification: passed.
- Separate Codex reviewer `review_ui_merge` inspected the actual scoped diff and contracts: no blockers. Independently ran 11 presentation tests, 91 account/theme JavaScript tests and the bundle check. Optional staff empty-footer-column polish was deferred; the staff header documentation link remains.
- Full Python suite before the final copy/spacing edits: 1294 passed, 103 PostgreSQL skips (included preexisting T42 work). This is historical local evidence, not the final isolated-head result. Final-head quality/PostgreSQL/Compose evidence is supplied by PR CI before merge. Browser rendering was not independently inspected.

## Nour payment gateway and client

The following checkpoints retain their original test and review scope. See the
[final evidence index](#nour-final-submission-evidence) for the merge, CI,
real-payment delivery and Abd Rahman's completed W4 follow-up.

W1 replaces the gateway stub using the existing Charge model and Alembic head.
W2 installs the marketplace adapter at the coordinator's existing import path.
The gateway commits its own row before returning the signed envelope. Checkout
uses the verified fields and retains its marketplace commit and audit ownership.

| Threat and acceptance | Condition and expected outcome | Control and evidence |
| --- | --- | --- |
| T11, T14 · A06/A11 | Missing or incorrect bearer token, malformed JSON, duplicate fields, or a request outside the charge schema cannot create a charge. | `gateway/__init__.py` authenticates before reading the body and uses strict payment parsing and validation. `tests/test_gateway.py` runs the real route on SQLite. |
| T12 · A13/A16 | Same key and canonical request replays either stored outcome. A different amount or card under that key gives 409. Two simultaneous database inserts leave one charge. | `gateway/__init__.py` uses the unique Charge key with `ON CONFLICT DO NOTHING`, then reads the winner in a new statement under PostgreSQL READ COMMITTED. This avoids duplicate-key details in database error logs during normal replay. `test_charge_persists_and_replays_across_app_instances` uses separate app instances. `test_simultaneous_charge_inserts_have_one_committed_winner` synchronizes two independent PostgreSQL connections at the insert. |
| T11, T18, T25 · A06/A11 | An altered envelope, valid signature with wrong bindings, malformed body, or transport failure must fail verification. An altered response over HTTP yields 502 with no order, payment, stock change or coupon use in marketplace. | `marketplace/services/gateway_client.py` uses the shared verifier and returns only verified fields. `tests/test_gateway_client.py` isolates the transport. `test_checkout_rejects_a_modified_response_from_real_gateway` uses the production client, gateway route, and both PostgreSQL databases with test-only response mutation. |
| T16, T25 · A11/A19 | A committed approval or decline emits one marketplace payment event. Replies and logs exclude credentials and raw payment protocol data. Persistence and verification failures use safe errors. | `test_checkout_persists_signed_outcome_over_http` asserts payment-event correlation and no second event on replay. The modified-response case checks the correlated rejection event. `test_failed_commit_rolls_back_and_returns_safe_error` checks that the underlying SQL error stays out of the response and logs. |
| T09, T10, T12, T20, T21 · A13–A15 | Same-key checkout, last stock unit, last coupon use, and concurrent same-Buyer coupon use produce one committed payment and one gateway charge. | `test_checkout_races_using_real_gateway` uses the existing checkout, inventory and coupon modules, real gateway HTTP, two migrated databases and concurrent checkout requests. |
| T40 · A13 | A gateway commit can survive marketplace rollback. An unchanged same-key retry can attach the original charge. A changed charge amount yields 409 and leaves the original charge for manual reconciliation. | `test_checkout_retry_after_marketplace_rollback` injects a marketplace-side failure after a real charge and checks both databases, both retry outcomes, and stock. The two databases have independent commits. |

Both of the contract's card outcomes use HTTP 200 at the gateway. The marketplace
client maps a gateway 409 to `ConflictError` and transport or verification
failures to `PaymentVerificationError`. The coordinator continues to own the
browser response, stock and coupon writes, and payment audit. Its existing test
fakes remain available for focused fault injection.

The release handoff to Abd Rahman originally called for using the existing
`charge_gateway` port with the private Compose gateway URL and distinct service
credentials. The [merged PR validation](#w1w2-on-merged-prs-15-and-16) now covers
the real client, PostgreSQL same-key recovery, and Seller shipping through Buyer
delivery. See also [merged Buyer W3/W5 evidence](#buyer-orders-and-delivery-evidence-nour-w3w5).
Abd Rahman retains the broader real-client Section 2 scenario and final W4 live
checks. T40 reconciliation and the team’s Section 12B decisions remain open.

### Local validation

The Windows host dependency install was blocked by a package-download TLS error.
Validation used the repository's Python 3.12 Docker image, the pinned development
requirements, and two new PostgreSQL 17 test databases.

| Command | Result |
| --- | --- |
| `python -m pytest tests/test_gateway.py tests/test_payments.py tests/test_checkout.py tests/test_contract.py -q` on the archived, unchanged baseline | 122 passed |
| `python -m pip check` | No broken requirements |
| `python -m ruff check .` and `python -m ruff format --check .` | Passed, 95 files formatted |
| `python -m alembic upgrade head` and `python -m alembic check` | Fresh marketplace database migrated, no drift |
| `python -m alembic -n gateway upgrade head` and `python -m alembic -n gateway check` | Fresh gateway database migrated, no drift |
| `python -m alembic downgrade base` and `python -m alembic -n gateway downgrade base`, followed by each upgrade and check above | Both disposable databases downgraded and upgraded, no drift |
| `python -m pytest -q tests/test_gateway.py tests/test_gateway_client.py tests/test_gateway_postgres.py` | 58 passed, including 11 PostgreSQL cases |
| `python -m pytest` with both dedicated databases configured | 1,267 passed |
| `python scripts/dev.py` and `python scripts/smoke.py` | Compose ready and smoke passed with the real gateway |
| `python -u -c "import scripts.attack_checkout as probe; probe.BASE='http://127.0.0.1:15000'; probe.main()"` on fresh Compose fixtures | 16/17 checks passed, including the last-unit race. The limiter case uses an empty items list and gets 422 before the limiter. |

A separate live limiter check used an actual published product and a correctly
shaped item list while omitting the other checkout fields. It returned ten 422s
and then 429, matching `test_checkout_and_coupon_rate_limits_are_independent`.
The existing probe script remains available for the cross-owner handoff.

```powershell
python -c "from scripts.attack_checkout import Session, product; buyer=Session('buyer@demo.local'); item=product(buyer,'Demo Notebook'); body={'items':[{'product_id':item['id'],'quantity':1}]}; statuses=[buyer.call('/api/checkout',body)[0] for _ in range(11)]; print(statuses); assert statuses[0]==422 and statuses[-1]==429"
```

Self-review inspected the tracked diff and all three new code/test files against
the contracts. This was the pre-integration self-review. The integrated commit
has a [separate final review record](#separate-final-w1w2-review).

The redirect regression `test_checkout_rejects_redirect_over_http_without_reading_its_body`
uses the real HTTP adapter and a gateway response with a redirect location and a
body larger than the client's limit. Checkout returns 502 without consuming the
redirect body or contacting the redirect target.
The follow-up passed Ruff lint and formatting checks and 190 focused tests
across the gateway, payment protocol, checkout, OpenAPI, and Section 2 suites,
with both dedicated PostgreSQL databases migrated.

### W1/W2 on merged PRs #15 and #16

The local integration uses fresh PostgreSQL databases and fresh Compose
volumes. It does not reuse charges created under the old gateway-key derivation.
The coordinator now passes `sha256(buyer_id:key:fingerprint)` as the same
opaque key accepted by W1/W2. The merged coordinator owns durable binding,
the marketplace transaction, and the payment audit.

- **A13, T12/T40** — `test_checkout_retry_after_marketplace_rollback` verifies
  the committed fingerprint and exact derived key, original charge recovery,
  and one order and payment with one stock decrement and coupon redemption.
  Changed addresses and equal-price item substitutions return 409 without
  gateway dispatch. Concurrent unchanged recovery returns one 201 and one 200.
  A changed server price keeps the gateway key, receives 409 and leaves the
  original charge and unresolved binding available for reconciliation.
- **T16/T25/T40** — The rollback test matches `payment_unrecorded` to the actual
  charge ID, status, amount, currency and Buyer. An independent marketplace
  read confirms the charge has no payment after rollback. A matching retry
  attaches that charge once. The event excludes the shipping address.
- **A11/A14–A17** — Real HTTP and PostgreSQL checks cover approval, decline,
  replay, last-unit and coupon contention. In
  `test_real_payment_shipping_and_buyer_delivery`, a verified real charge leads
  to Paid, then the owning Seller ships and the Buyer confirms delivery. The
  Buyer detail endpoint and orders page are reachable, and the stored payment
  still references the original gateway charge.

Reconciliation compares the charge ID from `payment_unrecorded` with the
gateway charge and marketplace payment. A charge with no matching marketplace
payment can remain unresolved if checkout cannot resume. An audit entry also
requires the marketplace to have verified the response and emitted the event.
The systems commit independently. Any deployment retaining pre-change charge
data must reconcile unresolved charges under the old key derivation before
allowing retries. Automated reconciliation remains outside W1/W2.

PR #15 removed the attempt deletion path. Its existing
`payment_attempted=false` describes the current request only. A same-key peer
may have dispatched, while the checkout UI can start with a different key.
Abd Rahman and Joud own that cross-request/UI follow-up. The conflict text
`Use a new checkout.` is also an Abd Rahman follow-up because an earlier charge
may need reconciliation. This integration leaves those behaviors intact.
Abd Rahman retains final W4 coverage, including the broader Section 2 scenario
and final live attack checklist with the real client.

| Integrated validation command | Result |
| --- | --- |
| `python -m pytest -q tests/test_gateway_postgres.py` | 15 passed |
| `python -m pytest` | 1,321 passed with PostgreSQL configured |
| `python -m pytest -m postgres -q` | 106 passed, 1,215 deselected |
| `python -m pip check`, `python -m ruff check .`, `python -m ruff format --check .` | Passed, 99 files formatted |
| `python -m alembic upgrade head`, `python -m alembic check`, `python -m alembic downgrade base`, then upgrade and check again, including the same sequence with `-n gateway` | Passed for both histories, no drift |
| `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs` | 38 passed |
| `python scripts/smoke.py` inside the isolated Compose service | Passed |
| Live Compose checkout, same-key replay, Seller ship, Buyer deliver, Buyer detail | 201 Paid, then 200 for each subsequent step |

Self-review checked the integrated diff against the contracts and confirmed that
checkout, Buyer and Seller runtime code, central authorization and migrations
match the merged baseline. The separate final review is recorded below.
Latest-head GitHub CI remains pending.

### Separate final W1/W2 review

Nour reported on November 27, 2026 that the separate independent review
conversation completed its review of
`c0028413a9cac2dc21e271d3ffaf346da2b59dcc` on `nour/gateway` and gave a
**Ready for PR** verdict with no W1/W2 implementation blockers. The reviewer is
identified here by the separate review conversation. The reviewer name or model,
exact review execution date, and reviewer-run test totals were not supplied.
The validation table above records the author-run evidence for the reviewed
commit, including 1,321 pytest, 106 PostgreSQL, 15 focused gateway and 38
frontend passes, both migration histories, and live Compose checkout and delivery.

- **Medium, reproduced at the reviewed head (T12/T40, A13).** A same-key peer can dispatch
  payment while another checkout reports `payment_attempted=false` for its own
  pre-dispatch failure. The UI can then discard the original key and submit a
  purchase under a fresh key, leaving a risk of a second charge. PR #15 keeps the
  original binding, and that protection is scoped to the original key. Nour
  confirmed that Abd Rahman (checkout) and Joud (Buyer checkout UI) were notified.
  This was open at the reviewed head. See the
  [combined lease and browser verification](#w1w2-on-merged-prs-1821) below.
- **Low, open.** The gateway client applies a two-second connect timeout and a
  five-second read-inactivity timeout, with a size limit on the streamed
  success body. Those limits do not enforce an end-to-end deadline. A peer
  that keeps the response active can extend the call while checkout holds
  locks. Recorded as a W1/W2 limitation without a transport change.

The review verdict is for PR submission. Final W4 and the broader real-client
Section 2 rerun remain with Abd Rahman. T40 manual reconciliation remains
necessary for unresolved charges across the two independent commits, and the
checkout conflict wording about starting a new checkout remains an open
Abd Rahman follow-up.

For the documentation follow-up, Ruff lint and format checks passed
(99 Python files already formatted), and
`python -m pytest -q -p no:cacheprovider tests/test_contract.py tests/test_payments.py tests/test_gateway_client.py`
passed all 53 tests. The new documentation anchors and `git diff --check`
also passed. These checks were run for the follow-up, separate from the
independent review and the integrated validation above.

### W1/W2 on merged PRs #18–21

November 28, 2026. The local integration is based on
`771cabc570d199b377992f946cc473500833a5bf`. The gateway implementation and
fingerprint-derived key contract are unchanged. Checkout owns the creator
lease and fencing token (marketplace migrations 0004 and 0005). The browser
requires durable retirement proof before releasing a dispatched key.

| Finding or contract | Combined evidence |
| --- | --- |
| T12/T40 and A13, peer takeover after a creator's pre-dispatch failure | `test_real_gateway_takeover_fences_retirement_after_peer_charge` pauses the creator between rollback and retirement, expires the persisted lease, and runs a peer on a separate connection through the real HTTP gateway. The peer charge survives marketplace rollback, the cleared token prevents the creator from retiring the key, and both checkout errors omit retirement proof. A subsequent guard 422 reports `payment_attempted=false` without proof even though the charge exists. Explicit retirement and changed checkout are refused. Unchanged retry attaches the original charge, with one stock decrement. The peer audit event correlates to the actual unrecorded charge. |
| Safe retirement and bounded duplicates | `test_real_gateway_peer_waits_on_creator_lease` observes the duplicate waiting on the attempt row or returning a bounded retryable 409. Where the creator retires, the committed row and response carry retirement proof, the duplicate and later retry of the retired key cannot dispatch, and a new key can charge once. Where the creator pays, the duplicate gets no retirement proof and replays the one paid order. |
| Failed retirement | `test_failed_retirement_leaves_real_gateway_retry_recoverable` injects a database error at the retirement update. The response carries no proof, the binding persists with its lease released, and an unchanged retry charges once through the real gateway. |
| Browser key release | The account UI suite runs the merged browser controller against DOM and HTTP doubles. It retains the original key on `payment_attempted=false` without proof, blocks a modified request, and permits a fresh key only after recognized committed retirement proof. Malformed or failed explicit closure retains the original key. These controller tests and the real HTTP/PostgreSQL tests validate complementary layers. |
| Recovery and reconciliation controls | The real-gateway suite also verifies approval, decline, contention, unchanged and concurrent recovery, same-total changed requests, changed-price conflicts, signed-response validation, and `payment_unrecorded` correlation across databases. The paid-to-delivered test uses real checkout, Seller shipping and Buyer delivery handlers. |

The reproduced automatic key replacement path is corrected in these combined
local cases and was confirmed by the [separate independent review](#independent-review-of-the-combined-gateway-and-retirement-flow).
CI on the eventual PR head, pre-merge verification, and Nour's explicit merge
approval are still required.
PR #17 remains draft on its existing remote head. Abd Rahman retains final W4
live checks and the broader real-client Section 2 rerun.

T40 remains a manual reconciliation limitation when a charge cannot be attached
to an order. The gateway still has connect and read-inactivity timeouts without
an end-to-end deadline. The checkout conflict wording about starting another
checkout remains an Abd Rahman follow-up. Preserve retirement tombstones and
do not downgrade a populated database below 0004, which would drop the
retirement marker.

| Local validation on the combined implementation | Result |
| --- | --- |
| `python -m pytest -q tests/test_gateway_postgres.py` | 19 passed |
| `python -m pytest` with fresh dedicated PostgreSQL databases | 1,388 passed |
| `python -m pytest -m postgres -q` | 120 passed, 1,268 deselected |
| `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs` | 69 passed |
| `python -m pip check`, `python -m ruff check .`, `python -m ruff format --check .` | Passed, 106 Python files already formatted |
| `python -m alembic upgrade head`, `current`, `check`, downgrade to `0004_checkout_attempt_lease` and re-upgrade, then downgrade to base and re-upgrade. Gateway clean upgrade and base round trip with `-n gateway`. | Marketplace head `0005_checkout_lease_token`, gateway head `0001_gateway`. All drift checks and round trips passed on disposable databases. |
| `python scripts/smoke.py` inside the isolated Compose marketplace service | Passed |
| Live Compose API flow | 200 retirement proof, 409 old-key rejection, 201 Paid with a fresh key, then 200 for replay, Seller ship, Buyer deliver and Buyer detail |

Self-review checked the resulting diff and verified that the merged checkout,
account UI, Seller and Buyer runtime, authorization configuration, and
migrations match `origin/main`. The gateway runtime matches the prior W1/W2
head. `git diff --check` and the new documentation anchors passed.

### Independent review of the combined gateway and retirement flow

Nour reported on November 28, 2026 that the separate independent reviewer
reviewed `a4f84dfe3037e226d16916cb16807286e720bc7f` on `nour/gateway`.
The reviewer confirmed that the original T12/T40 (A13) duplicate-charge
merge blocker is resolved on the combined implementation and that PR #17 may
proceed to final CI and pre-merge verification.

| Independently executed validation | Result |
| --- | --- |
| Full Python suite with PostgreSQL configured | 1,388 passed, including 120 PostgreSQL tests |
| Focused gateway integration suite | 19 passed, a subset of the PostgreSQL coverage above |
| Account, Buyer Orders and Seller frontend suites | 69 passed |
| Marketplace and gateway Alembic histories | Both passed |
| Ruff lint and format checks | Passed |

The isolated Compose smoke and live retirement and Paid-to-Delivered results
in the preceding table are author-run evidence. Independent Compose execution
was not reported.

- **Conditional Medium, mixed-version deployment (T12/T40).** Pre-0005
  checkout workers do not enforce the fencing-token invariant. Drain in-flight
  checkout requests and stop all pre-0005 checkout workers before serving
  traffic with the new fencing-token implementation. Preserve the retirement
  tombstones during migration, deployment, and any recovery. Mixed-version
  checkout traffic is unsafe. See [the deployment contract](CONTRACTS.md#checkout-integration-details-abd-rahman-compatible-clarification).
- **Duplicate-wait documentation.** The approximate five-second budget covers
  attempt resolution and its row-lock wait. Initial reservation and unique-key
  insert contention can wait outside that budget. This is not an end-to-end
  checkout deadline.
- **Low, malformed success response.** The Buyer checkout controller reads
  fields from a successful order envelope and can save an incomplete order
  as a completed attempt. Joud owns validating the success envelope before
  treating it as completion and preserving recovery for malformed success.
  This follow-up makes no runtime change.

T40 manual reconciliation, the lack of a gateway end-to-end deadline, and
the checkout conflict wording follow-up remain open. Abd Rahman retains final
W4 live validation and the broader real-client Section 2 rerun (done in PR #26). Latest-head
CI, pre-merge verification, and Nour's explicit merge approval remain required.

Documentation follow-up validation used a read-only workspace mount.
`python -m pytest -q -p no:cacheprovider tests/test_contract.py tests/test_checkout_retirement_ui_contract.py`
passed 22 tests. Ruff lint and format, documentation anchor checks, and
`git diff --check` also passed.

### W1/W2 integration with merged PRs #22–24

The final integration uses `b1edb1919b3821838450521589064e71cc82965d` as
its main baseline. The gateway endpoint, shared payment helpers and verified
client match independent review head `a4f84df`. Checkout, browser controllers,
Seller and Buyer runtime, policy, and migrations match the merged baseline.

- Joud's PR #22 addresses the Low malformed-success finding. The checkout UI
  validates the order ID, status, and integer-cent total before saving or
  displaying a completed checkout, including when it restores saved state.
  Malformed responses preserve recovery. The existing controller regressions
  verify this behavior.
- Abd Rahman's PR #23 addresses the deployment and duplicate-wait documentation
  findings. Its README and migration notes require stopping older workers and
  preserving retirement tombstones. The five-second budget covers polling and
  attempt-row locking. The initial reservation insert and later locks or
  gateway I/O remain outside that budget.
- PR #24 adds the Souq presentation and theme tests. The complete frontend
  check includes those tests alongside the account, Buyer and Seller suites.

Abd Rahman confirmed the required rollout procedure and authorized integration.
Drain in-flight checkout requests and stop all pre-0005 workers before serving
traffic with the fencing-token implementation. Preserve retirement tombstones
and avoid downgrading a populated database below 0004. The rollout procedure
is confirmed. Disposable Compose validation provides no evidence of compliance
on any separate deployed environment.

The independently reviewed duplicate-charge resolution remains in effect.
T40 manual reconciliation, the gateway end-to-end deadline limitation and
Abd Rahman's checkout conflict wording follow-up remain. Abd Rahman also
retains final W4 and the broader real-client Section 2 verification. Final CI
must run on the eventual PR head, and merge requires Nour's explicit approval.

| Author-run validation on the final integration | Result |
| --- | --- |
| `python -m pytest -p no:cacheprovider` with dedicated PostgreSQL databases | 1,444 passed |
| `python -m pytest -m postgres -q -p no:cacheprovider` | 120 passed, 1,324 deselected |
| `python -m pytest -q -p no:cacheprovider tests/test_gateway_postgres.py tests/test_checkout_retirement_postgres.py` | 26 passed, including 19 real-gateway cases |
| `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs tests/souq_theme.test.cjs` | 102 passed |
| `python -m pip check`, `python -m ruff check --no-cache .`, `python -m ruff format --check --no-cache .` | Passed, 112 Python files already formatted |
| Alembic `upgrade head`, `current` and `check` in both histories, then marketplace `downgrade 0004_checkout_attempt_lease` and re-upgrade, plus `downgrade base` and re-upgrade in both histories | Passed with no schema drift. Marketplace head `0005_checkout_lease_token`, gateway head `0001_gateway`. Disposable databases only. |
| `python scripts/smoke.py` in the fresh Compose project | Passed |
| Live API flow on the isolated Compose stack | 200 retirement proof, 409 old-key rejection, 201 Paid, then 200 for same-key replay, Seller ship, Buyer deliver and Buyer detail |

The integration self-review found no change to W1/W2 runtime or gateway tests
since `a4f84df`. The resolved conflicts and follow-up edits are documentation.
The upstream implementation and regressions from PRs #22–24 remain intact.
Documentation anchors and `git diff --check` passed.

### W1/W2 integration with storefront polish PR #25

The local integration uses `7555a39f4ab34a79330587a045f41e0d4beea8a8`
as its main baseline. The delta from `b1edb19` changes light-mode CSS,
customer copy and navigation, and related assertions. The account controller
changes only two display messages. Checkout form identifiers, request fields,
CSRF, retirement proof, and recovery behavior are preserved. The API and
authorization configuration are unchanged. The storefront and gateway
acceptance records are both retained.

Gateway runtime and tests match the reviewed W1/W2 implementation. Teammate
runtime, migrations and smoke scripts match the updated main baseline. The
earlier complete combined validation remains recorded above. The presentation
delta calls for targeted regression checks and introduces no substantive
W1/W2 implementation change requiring another independent code review.
Nour reported that main CI #107 passed. That baseline result does not replace
latest-head CI for the eventual PR update.

| Author-run validation for the PR #25 integration | Result |
| --- | --- |
| `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs tests/souq_theme.test.cjs` | 102 passed |
| Focused pytest run covering Souq presentation and review corrections, account pages and API, checkout, recovery, retirement UI contract, checkout review regressions, HTTP and OpenAPI contracts | 257 passed |
| `python -m pytest -q -p no:cacheprovider tests/test_gateway_postgres.py tests/test_checkout_retirement_postgres.py` | 26 passed on two fresh disposable PostgreSQL databases, including 19 real-gateway and 7 retirement cases |
| `python scripts/build_styles.py --check` | Generated CSS bundle matches sources |
| `python -m pip check`, `python -m ruff check --no-cache .`, `python -m ruff format --check --no-cache .` | Passed, 112 Python files already formatted |
| Acceptance anchors, conflict-marker scan and `git diff --check` | Passed |

The single-version deployment requirement and tombstone preservation still
apply. T40 manual reconciliation, the gateway deadline limitation, checkout
conflict wording, and Abd Rahman's final W4 and real-client Section 2 work
remain open.

## W4 final verification with all real modules (Abd Rahman, November 29, 2026)

Main at `25df149` (Nour's PR #17 merged): checkout runs with real inventory, real
coupons, the real gateway client and the private gateway service. This section closes
the W4 items assigned to Abd Rahman. It supersedes the "W4 rerun pending" notes on the
T09, T10, T19, T20 and T21 rows above and in the lease/retirement sections.

**1. Automated, real gateway over HTTP, two PostgreSQL databases (CI `postgres` job).**

| Evidence | Covers |
| --- | --- |
| `tests/test_gateway_postgres.py` (Nour): `test_checkout_races_using_real_gateway` (same key, last unit, last coupon, per-buyer coupon); `test_checkout_retry_after_marketplace_rollback` (unchanged, changed, concurrent, price); `test_real_gateway_peer_waits_on_creator_lease`; `test_real_gateway_takeover_fences_retirement_after_peer_charge`; `test_failed_retirement_leaves_real_gateway_retry_recoverable`; `test_checkout_persists_signed_outcome_over_http`; `test_checkout_rejects_a_modified_response_from_real_gateway` | Checkout recovery (T12/T40), the lease, fencing and retirement, the races (T09/T10/T21) and signed-result verification, rerun with the real client and gateway |
| `tests/test_w4_real_gateway_postgres.py::test_section2_scenario_with_the_real_gateway` (new, Abd Rahman) | Broader Section 2 scenario, asserting no injected ports. A Paid order with a coupon has a server total (900), a real Approved charge and a matching Payment row. Same-key replay, changed request, client-total/status tampering and coupon reuse send no HTTP request to the gateway (counted from its request log). A declined card WITH a coupon gives a Failed order that keeps the attempted coupon and discount, a real Declined charge, no stock change and no coupon use; that Buyer then uses the coupon successfully. Another Buyer cannot read the order. Seller ships and Buyer confirms delivery. Finance items have exactly the Payment schema fields and no address or emails. Audit has one payment event per outcome with the real charge IDs and no address, emails or card labels (T19/T20/T25) |

**2. Manual browser check on the Compose stack (Souq UI, November 29).** All seven
expected outcomes were observed:
- a Paid order appears in My orders;
- `WELCOME10` gives the server total ($18.00);
- reusing `WELCOME10` is refused with "No payment was made", and the Buyer can correct the checkout;
- `EXPIRED10` is "not valid";
- `TEST-DECLINE` gives a Failed order;
- the page blocks a quantity above stock (the server-side refusal is covered by `test_checkout.py::test_quantity_above_stock_is_a_conflict_without_charge`);
- repeated purchases give no duplicate orders, and stock decreases once per order.

**3. Live attack checklist (`scripts/attack_checkout.py`, fresh Compose stack).** The
script now also checks:
- concurrent same-key duplicates (one order, stock decreased once);
- the retirement proof on a pre-payment rejection, and `checkout_retired` on reuse of that key;
- Finance seeing the real gateway charge with no address;
- anonymous checkout (401) and a missing CSRF token (400);
- the gateway port being unreachable from the host.

The executed run output (N/N checks passed) is recorded in the W4 PR description.

**Rate-limit findings from the live run (T26), after the independent review.**

1. *Limits fire on the deployed app.* Inside the container through Waitress, wrong
   logins gave `[401 x5, 429, 429]` and guard-passing checkouts gave a 429 after the
   limit (`attack_checkout.py --rate-limit-only`). From the Windows host addressed as
   `http://127.0.0.1:5000`, wrong logins gave `[401 x5, 429, 429]`. One IP and one Buyer
   were used, so these runs show that a limit fires. The independence of each key is
   covered by unit tests: `test_http.py::test_login_rate_limit_is_enforced` (per IP),
   `test_account_hardening.py::test_login_account_limit_survives_ip_rotation_and_switching_login_routes`
   (per account) and `::test_buyer_rate_limit_survives_ip_rotation` (per Buyer, checkout
   and preview).
2. *The earlier host "no 429" was an addressing artifact.* The script used
   `http://localhost:5000`. On this Windows host, the same probe via `localhost` gave
   `[429, 401, 401, 401, 401, 401, 401]`. The first request reached the Compose process
   and was still limited; the later ones did not reach it consistently: they never got
   429, and the container log showed fewer `login_failed` events than 401 answers. The
   exact second listener was not identified, since IPv4 `netstat` showed none. The
   script now defaults to `http://127.0.0.1:5000` (override with `MARKETPLACE_URL`), and
   its rate-limit checks are real PASS/FAIL again. Demos must use `127.0.0.1`.
3. *Per-process limiter store (design limit).* `RATELIMIT_STORAGE_URI` defaults to
   `memory://`, which is per process. The Compose app runs one Waitress process. Any
   deployment with several processes or hosts must configure a shared store, or each
   process enforces its own budget.
4. *Guard rejections are not counted (Low, code-level).* `create_app` registers the
   central guard (`install_policy`) before the limiter that `register_auth` creates. A
   request the GUARD rejects (anonymous, wrong role, invalid or empty cart, P3 denial)
   is answered before any limit is counted. That allows unlimited cheap guard work and
   unlimited `authorization` deny audit lines (log flooding, T26). Handler-reaching
   requests are limited as shown above. **Resolved by Zakaria in PR #27:** route
   budgets for login, checkout, retirement and coupon preview now run as application
   limits before the central guard (`tests/test_section2_limiter.py`, see "Section 2 T26
   ingress coverage").

**Follow-up fixed here.** When the gateway refuses a reused key (`gateway_key_conflict`),
the message no longer says "Use a new checkout." The earlier charge under that key may
exist without an order (T40), so it now points the Buyer to My orders. The response
keeps `payment_attempted=true` and gives no retirement proof
(`test_checkout.py::test_same_key_retry_after_price_change_is_refused_without_new_charge`).

**Remaining, outside W4.** T40 reconciliation of a charge whose order can never
complete stays manual (operator reconciliation; no refund or cancellation flow). T42
checkout protection is documented in "T42 checkout protection for suspended Sellers". The section
12B team decisions are recorded separately.

## Section 2 T26 ingress coverage

`tests/test_section2_limiter.py` exercises the early checkout IP budget
with anonymous, wrong-role, empty-cart and P3-denied requests. The first
ten requests receive their normal guard responses. The next returns 429
before authorization. This supplements the previously recorded W4 run.

## Joud final account/session and checkout evidence (November 29, 2026)

Checked against fetched `origin/main` at `d6506e9`. Git first-parent history
confirms the following PRs are merged and ancestors of this baseline. This index
supersedes Joud's historical "unmerged", unavailable-retirement and pending
real-module integration notes; earlier test counts retain their original scope.

| Joud contribution | Merged PR | Code and recorded evidence |
| --- | --- | --- |
| Accounts/Admin/session and Buyer checkout UI; CSRF, session revocation/expiry, throttling and strict account fields (T06/T07/T13/T15/T17) | [#12](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/12), `65708e6` | `marketplace/accounts.py`, `marketplace/auth.py`; `tests/test_accounts.py`, `tests/test_account_hardening.py`; historical security review |
| Final account/session denial logging after locked rechecks (T07/T16) | [#14](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/14), `af11d47` | [Denial-audit evidence](#joud-section-2-handoff-final-accountsession-denial-audit-t07t16): 39 local cases and 18 dedicated PostgreSQL lock-wait cases, with their execution scope recorded there; `tests/test_account_denial_audit.py`, `tests/test_account_denial_audit_postgres.py` |
| Buyer checkout recovery, explicit durable retirement proof and unused-key closure after guard denial (T12/T40) | [#19](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/19), `d659595` | [Retirement correction](#pr-19-review-fix-correct-invalid-checkouts-after-durable-retirement), [guard-level recovery](#pr-19-second-review-fix-close-keys-rejected-before-checkout-t12t40); `tests/account_ui.test.cjs`, `tests/test_checkout_retirement_ui_contract.py`, `tests/test_checkout_retirement_postgres.py`. Uses Abd Rahman's PR #18 lease/retirement and PR #21 fencing follow-up; those remain his contributions. |
| Validate successful and stored order summaries before allowing a new purchase (T12/T40) | [#22](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/22), `0703205` | [Response-validation evidence](#joud-validate-successful-checkout-order-fields-november-28-2026); `marketplace/assets/accounts.js`, `tests/account_ui.test.cjs` |

Current behavior: a dispatched key and request survive errors and reloads. The
browser releases an unresolved attempt only on valid server retirement proof;
`payment_attempted=false` alone is insufficient. A valid confirmed order permits
an explicit new purchase. Unmatched charges that cannot complete require manual
reconciliation; an empty My orders list is not proof that no charge occurred.
[T41 evidence](#t41-admin-self-suspension-decision-joud-november-27-2026) records
the existing Admin self-suspension safeguard without claiming a new feature.

Cross-owner integration is established separately by the
[W4 real-module evidence](#w4-final-verification-with-all-real-modules-abd-rahman-november-29-2026)
in merged [PR #26](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/26).
Zakaria's supplied November 29 handoff reports a fresh-database browser rehearsal
on `d6506e9`: WELCOME10 preview at $18.00, Failed decline, coupon reuse on a new
Paid order, reload persistence, Seller shipment and Buyer delivery. It also reports
passing quality, PostgreSQL and Compose smoke CI. These are team-reported results,
not a browser rehearsal or remote CI rerun by this documentation author.

The original W4 T26 startup finding is addressed by merged
[PR #27](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/27)
at `d6506e9`; see the ingress coverage immediately above. Demo URL:
http://127.0.0.1:5000. Admin and Finance use Postman or Swagger. Finance locking,
T42 status and shared audit access/retention decisions remain with their owners.
This handoff changes documentation only; OpenAPI `x-status` stays unchanged.

Local validation of this documentation handoff: `python -m ruff check .`,
`python -m ruff format --check .`, acceptance-anchor checks and
`git diff --check` passed. `node --test tests/account_ui.test.cjs` passed all
86 tests. `python -m pytest` could not collect tests because the local Python
environment lacks `flask_login`; no new backend or PostgreSQL pass is claimed.
The documentation diff was self-reviewed; a separate AI diff review and remote
CI on this branch have not been performed.


## T42 catalog visibility (Roua, November 29, 2026)

Base: main `b6e5606`, after Abd Rahman's merged T42 checkout PR #29 and Zakaria's
submission runbook #30. Roua's branch is `codex/roua-t42-catalog`, published in
[PR #31](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/31).
This supersedes historical notes that T42 has no recorded decision: mitigation,
not acceptance. It does not supersede PR #29's checkout implementation or W4 results.

`marketplace/routes.py::public_products_query` joins Product to User and excludes
suspended Sellers before ID ordering/limiting for HTML/JSON catalog/search and
checkout selection. `product_context` uses a current DB suspension scalar to hide
direct public/Buyer access with 404. Central P1 keeps Draft/owner rules; Admin's
existing Published access remains. Suspension never rewrites publication status.
The checkout/P3 context is unchanged, preserving paid replay and T12/T40 recovery.
No checkout/gateway/coupon/inventory/model/migration/configuration change is included.

| Threat / sequence | Expected safe result | Named test (SQLite HTTP unless noted) |
| --- | --- | --- |
| T42 browse/search/direct reads after suspension | Excluded for Visitor/Buyer/other Seller/Finance; direct 404 except Admin Published access; reactivation restores Published visibility | `test_suspension_hides_catalog_and_search_then_reactivation_restores` (five cases) |
| T01/T42 checkout selection and Draft reactivation | Suspended product absent from selection; Draft stays hidden after reactivation | `test_checkout_selection_hides_suspended_seller_and_drafts_stay_hidden` |
| T01/T07 own-product access | Seller reads own Draft/Published; suspended Seller's session is denied | `test_seller_own_draft_and_published_access_preserved` |
| T42 real Admin suspend/reactivate | Hidden with unchanged publication; rejected purchase has retirement proof/no charge/order/stock effects, then one purchase succeeds after reactivation | `test_admin_suspend_reactivate_changes_visibility_without_publication_mutation` (real handlers/inventory/coupons, test gateway double) |
| T06/T42 stale Seller identity-map object | Independent writer commits suspension; direct context still reads current DB scalar | `test_direct_visibility_reads_database_even_with_stale_seller_in_identity_map` (independent SQLAlchemy Session) |
| T26/T42 more than 100 earlier hidden listings | Eligible later product remains in HTML/JSON catalog/search and checkout selection; filter precedes cap | `test_suspended_listings_are_filtered_before_the_cap` |

All ten cases are in `tests/test_catalog_seller_suspension.py`. Focused command:
`.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider tests/test_catalog_seller_suspension.py tests/test_checkout_seller_suspension.py tests/test_contract.py -q`:
22 passed, zero failed/skipped (8.38 s). This checks compatibility with the actual
merged #29 tests without editing them. Other validation results are recorded below
when complete; earlier branch counts are historical, not results for this split.

The unchanged visibility implementation had a separate Codex review on November 28
with no actionable findings, on the older integration base. That review remains
historical. A fresh independent review of this split is recorded below; actual
latest-head CI and merge status are recorded on PR #31. The original integration commits
`7934c71`, `cb6ee14`, `c532fa5`, retained stash and byte-hashed backup are preserved;
none of those checkout commits will be pushed from this branch. `lecture slides/`
is untouched. Real-gateway evidence in #17/#26 and the earlier rehearsal are not a
new combined browser test of this branch. T40 reconciliation remains manual.


### Catalog branch final local validation

Executed November 29 after the source/test changes above, on the `b6e5606` base:

- `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q`
  (environment variable set separately in PowerShell): **1347 passed, 123 skipped**,
  zero failures/errors, 499.20 s; all 1470 tests collected. Windows Python 3.13.9;
  neither PostgreSQL test URL is set on the host. Every skip requires PostgreSQL.
- `.venv/Scripts/python.exe .local/run_t42_catalog_pg_20261129.py`: **123 PostgreSQL
  passed, 1347 deselected, zero failed/skipped**, 66.15 s, in a disposable Linux
  Python 3.12 / PostgreSQL 17 runner. The inner command was `python -m pytest -m
  postgres --tb=short -q -o cache_dir=/tmp/souq-pytest-cache`. This includes the
  existing merged real-gateway/W4, checkout/suspension and retirement regressions;
  the ten new visibility cases themselves use SQLite, not PostgreSQL or a browser.
- That runner passed `python -m pip check`, marketplace and gateway Alembic
  upgrade/head and drift checks, then downgrade/base and upgrade/head for both
  histories. No schema drift. Only disposable databases were used; demo data and
  volumes were untouched and owned QA containers/network were removed.
- `.venv/Scripts/python.exe -m ruff check .` and `python -m ruff format --check .`
  (using the same venv): passed, 117 files already formatted.
- `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs tests/souq_theme.test.cjs`:
  **102 passed**, zero failed/skipped.
- `git diff --check`: passed. `marketplace/routes.py` is byte-identical to the
  previously reviewed visibility implementation. Checkout code and its existing
  SQLite/PostgreSQL tests have no diff against `b6e5606`.

Logs: `.local/t42-catalog-full-20261129.log`,
`.local/t42-catalog-postgres-running-20261129.log`,
`.local/t42-catalog-postgres-20261129.json`. The first database attempt could not
connect because Docker Desktop was stopped; it created no database or containers.
Docker Desktop was then started and the complete isolated run above passed.
Application/test files did not change during the final full run; only this
validation record was added afterwards. No test was removed or weakened.

The local review bundle `.local/t42-catalog-review-20261129.diff` includes the full
base diff and both new files, excluding lecture slides. The local PR description
is `.local/t42-catalog-pr-body-20261129.md`. Those are preparation snapshots; the
user later authorized publication and conditional merge, and PR #31 was opened.
The fresh review below supersedes preparation-era pending notes; the combined
browser/submission rehearsal remains separate. Older rehearsals are not new ones.


### PR #31 publication and independent review

November 29: user authorized pushing only `codex/roua-t42-catalog`, opening its PR,
a fresh independent AI diff review, notification and self-merge after required
latest-head checks pass. PR #31 is published; its thread notified
`@AbdulRahman-Habbal` and `@ZakariaLabban`. The old integration branch was not pushed.

Separate read-only reviewer `/root/catalog_review` inspected the actual
`b6e5606..e52515c` diff, required contracts/config/security/assignment/threat-model
sections and unchanged callers. **No actionable findings**, no implementation fixes.
Independently executed: focused visibility + merged T42 checkout + contract tests,
**22 passed (10.43 s)**; Ruff, formatting (117 files) and whitespace checks passed.
The reviewer inspected retained full/database logs but did not rerun those suites.
See T42_CATALOG_REVIEW.md for scope and limits. Subsequent edits record publication
and this result only; application/tests remain exactly as reviewed and fully tested.

Latest-head `quality`, `postgres`, `compose-smoke` must pass before merge; CI and
merge links are recorded in PR #31 rather than asserted before they finish.
Final combined browser rehearsal and CI on the submission commit remain required.
No new distributed T40 guarantee or live-deployment verification is claimed.

## Nour final submission evidence

This index supersedes the pending merge, approval, CI, real-payment delivery
and W4 statements in Nour's historical checkpoints above. Each result applies
to the revision and execution scope recorded here.

| Work | Merged implementation and final evidence |
| --- | --- |
| Nour W3/W5 | [PR #16](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/16) merged at `b5cdb17`. The [Buyer feature record](#buyer-orders-and-delivery-evidence-nour-w3w5) includes author-run HTTP, rendering, browser and PostgreSQL coverage, including 1,245 Python passes with 89 PostgreSQL cases. It starts the lifecycle from a Paid fixture. The [independent review](#separate-independent-w3w5-review) reported 1,156 non-PostgreSQL Python and 38 Node passes, plus static checks. It inspected PostgreSQL and Compose, and a separate follow-up executed eight focused Python checks. [PR CI #59](https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/45626495444) passed all three jobs on `909e18c`. |
| Nour W1/W2 | [PR #17](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/17) merged at `25df149`. The [independent combined review](#independent-review-of-the-combined-gateway-and-retirement-flow) at `a4f84df` confirmed resolution of the duplicate-charge blocker. Independent results were 1,388 Python passes, including 120 PostgreSQL cases, plus 69 frontend passes, Ruff and both migration histories. The [author's full integration](#w1w2-integration-with-merged-prs-2224) at `d216b6a` passed 1,444 Python tests, 102 frontend tests, Compose smoke and the live payment-to-delivery lifecycle. The [author's targeted checks](#w1w2-integration-with-storefront-polish-pr-25) at `6a116eb` passed 257 focused Python tests, a separate 26-test PostgreSQL run, 102 frontend tests and static checks. |
| W1/W2 GitHub CI | [Push CI #108](https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/46230520687) and [PR CI #109](https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/46230523856) each passed `quality`, `postgres` and `compose-smoke` on `6a116eb`. [Main CI #110](https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/46231392584) passed the same three jobs on `25df149`. |
| Abd Rahman W4 and final delivery | [PR #26](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/26) merged at `6e6022c`. The [W4 record](#w4-final-verification-with-all-real-modules-abd-rahman-november-29-2026) documents the [real-gateway Section 2 PostgreSQL scenario](../tests/test_w4_real_gateway_postgres.py), including real payment, Seller shipping and Buyer delivery. Abd Rahman recorded 27/27 live attack checks and seven browser checks, and corrected the gateway-conflict message to direct the Buyer to My orders. [PR CI #113](https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/46262631261) passed all three jobs on `d07e401`. See also Zakaria's Section 2 submission checklist. |

Nour owns the gateway, its verified client and Buyer orders. Abd Rahman owns
checkout coordination, lease fencing and W4. Joud owns Buyer checkout and
recovery UI behavior. The earlier fixture lifecycle and 16/17 live probe retain
their original scope. The later real-payment lifecycle and W4's 27/27 result
are separate evidence.

T40 still requires manual reconciliation when an existing gateway charge
cannot be attached to a marketplace payment. When available, use the
`payment_unrecorded` audit to correlate the gateway charge and marketplace
payment by charge ID. The gateway client's connect and read-inactivity
timeouts and response size limit provide no end-to-end deadline. Before
serving traffic with migration 0005, drain
in-flight requests, stop every pre-0005 checkout worker and preserve retirement
tombstones. See the [single-version deployment requirement](../README.md#migrations).

## November 30 full-main security rerun and threat-model revision

The shared tested implementation commit is recorded once in section 1 of the
revised [Marketplace Threat Model v2](threat_model/Marketplace_Threat_Model_v2.html#s1).
It was fetched from main and tested from a fresh archive in isolated containers,
with independent disposable PostgreSQL databases and a separate rebuilt Compose
stack. The [captured run](threat_model/evidence/2026-11-30/RUN.txt) preserves the
exact commands/results and their execution scope. This documentation revision
does not change application code, migrations, policy or endpoint status.

| Executed check | Result and scope |
| --- | --- |
| Full fast Python suite, `python -m pytest -m "not postgres" --cov=marketplace --cov=gateway --cov=shared` | 1,347 passed; no failures/errors/skips; 95% combined backend line coverage. SQLite/HTTP/rendering/fault-injection cases retain their test-specific adapter scope. |
| Full PostgreSQL suite, `python -m pytest -m postgres` | 123 passed; no failures/errors/skips. Includes real HTTP gateway tests on both databases and explicit fake-adapter PG cases. |
| `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs tests/souq_theme.test.cjs` | 102 passed. These are controller tests, not a new manual browser rehearsal. |
| Both Alembic histories | Fresh upgrade, schema-drift checks and empty-test-database downgrade/upgrade passed. |
| Dependency consistency, Ruff lint/format, generated CSS | Passed. No external dependency advisory audit was performed. |
| Live smoke | Passed: readiness, catalog, CSRF/login, account, policy denial, checkout and logout. |
| Live `scripts/attack_checkout.py` | 25/25 executed checks passed. Its seeded last-unit case was skipped because smoke had bought that randomly selected item; this was not counted as a pass. |
| Supplemental live probe | 33/33 passed, including creation/publication of a dedicated single-stock product and two-Buyer 201/409 race with final stock zero; Paid → Shipped → Delivered and denied state/ownership attacks; Admin and T42 suspension/reactivation controls. |
| Focused logs/secrets/ports | Captured log sample excluded the tested demo password/address/card labels; generated local secret values were absent from tracked baseline files. Gateway/DB host ports were unpublished. This is not an exhaustive leakage audit. |

Totals: **1,572 automated passes and 58 executed live checks**. The two categories
remain separate. Deselected pytest marker groups ran in the other full suite.
Temporary test containers/networks/volumes were removed; original demo data was
not used. The archive contains JUnit results, command/live logs and the captured
supplemental probe source, without `.env` or generated credentials.

Shared checkout evidence is recorded once in PDF section 11 (S1–S4), using real
inventory, coupons, production gateway client over HTTP and both PostgreSQL
databases. `test_checkout_persists_signed_outcome_over_http[False]` and the W4
Section 2 scenario verify a signed decline with coupon leaves stock and coupon
use unchanged. `test_checkout_races_using_real_gateway` covers `last_unit`,
`last_coupon`, `per_buyer_coupon` and `same_key`, asserting exactly one committed
charge with the matching order/payment and exact resource effects. Named
rollback/retry cases preserve payload binding and avoid duplicate charges.

The revised PDF's 30 section-9 rows contain actual code, named tests, result,
coverage, owner and limits. All **107 named references** were checked against
source functions and captured passing JUnit cases. The 48-operation endpoint
inventory is derived from OpenAPI and policy configuration; route/action/owner
contract tests passed in the full run. Original inherent-risk scores and
T01–T27/T40–T42 IDs are unchanged. The corrected DFD distinguishes HTTP,
PostgreSQL connections, stdout and operator startup, retains the gateway as a
team-built process, and includes optional external SMS. HTML is editable source
for the same PDF; JSON inventories are supporting data, not another register.

No whole-system security guarantee, new remote CI run, manual browser rehearsal,
separate independent review of this documentation diff or teammate approval is
claimed. W3 remains partial: Finance coupon creation's locked actor/session
recheck and final denial evidence are open. T40 manual reconciliation, T27
unique-human limitations, TLS, log/data access/retention, DB runtime privilege
and image/supply-chain residual decisions remain explicit. This revision does
not invent team risk acceptance. T41/C1 and both T42/C2 controls are implemented
and tested rather than listed as unimplemented recommendations.

Documentation revision checks: repository Ruff lint and formatting passed;
`python scripts/validate_threat_model.py` validated all 30 rows, 107 named
references and 48 operations; all six `tests/test_contract.py` cases passed.
The PDF was rebuilt from HTML and checked for all named references, one shared
baseline, no empty pages and no replacement characters, with print-layout
overflow checks and visual inspection of the DFD and traceability layout.
See [revision check output](threat_model/evidence/2026-11-30/REVISION_CHECKS.txt).
The full runtime results above are the preceding main-baseline run, not a claim
that documentation-only changes triggered a second full backend rerun.

## December 1 optional product images

User-requested implementation is on `codex/secure-product-images`, with the tested
code commit recorded once in section 1 of the updated
[v2 threat model](threat_model/Marketplace_Threat_Model_v2.html#s1). This is local feature
work, not a claim of merge, teammate approval, independent AI diff review or
remote CI. Existing product/Seller ownership is preserved; OWNERSHIP.md contains
the cross-owner handoff and migration 0006 coordination note.

| Validation | Result |
| --- | --- |
| Full `python -m pytest -q -m "not postgres"` | **1,392 passed**, 129 deselected, no failures/errors/skips in the final run. |
| Full `python -m pytest -q -m postgres` | **129 passed**, 1,392 deselected, including real gateway regression and six new image lock/quota/atomicity cases. |
| All four Node controller/theme suites | **108 passed**, including new raw-file, optional-create, remove/fallback, validation and uncertain-write tests. |
| Both Alembic histories | Upgrade, drift check and empty-test-database downgrade/upgrade passed; marketplace head `0006_product_images`, gateway unchanged. |
| Quality | pip check, Ruff lint/format and generated CSS check passed. Fresh line coverage was not measured for this feature. |
| Live rebuilt isolated stack | Smoke passed; **25/25** executed checkout attacks plus **33/33** supplemental stock/workflow/Admin/T42 checks. Seeded stock race was skipped after smoke consumed it, then passed with a dedicated one-stock product. |
| Automated Chromium image workflow | **15/15** checks passed: create with photo, generic without photo, replace, remove to illustration, publish/catalog/checkout rendering, private Draft read denial, wrong-role write, missing CSRF, SVG and MIME-spoof refusal, no script errors. |
| Restart persistence | **1/1**: normalized image digest unchanged after marketplace restart and repeat seed. |

Totals: **1,629 unique automated cases and 74 live/browser/persistence checks**.
Captured results and probe sources are in
[the image-feature archive](threat_model/evidence/2026-12-01-images/RUN.txt).
Earlier failed presentation assertions expected the pre-image form inventory;
the exact new optional/required file controls were added without dropping
original inputs/constraints. The 35-case presentation rerun and final full run
passed. Screenshots contain synthetic product photos only.

`tests/test_product_images.py` covers real JPEG/PNG/WebP decode, EXIF/trailer
stripping, active/non-image/URL input, MIME mismatch, animation, truncation,
compressed PNG metadata, side/pixel checks before load, normal/chunked body caps,
unchanged JSON limits, P1/P2/CSRF, revocation/ownership after decode, storage and
rate quotas, atomic failed replacement, fixed headers and deferred BLOB reads.
`tests/test_product_images_postgres.py` observes actual Seller-row lock waits
before suspension/version/verification/ownership changes, quota contention and
concurrent replace/remove. Existing checkout/gateway/stock tests still pass.

The current model has 31 threats, including new T43 and its provisional inherent
score, with 124 named passing references and 51 endpoint operations. Original
threat IDs/scores are preserved. A6 is reopened specifically for raster uploads;
no arbitrary uploaded file execution, user URL fetching or runtime shell is
introduced. No filenames/original uploaded bytes are persisted. The live stack
used fresh source over the prewarmed pinned-dependency image and ran non-root;
a second complete cold-network canonical dependency download was not performed.
The standard Dockerfile installs the new pinned Pillow dependency on rebuild.

Metadata stripping is not visual-content redaction. Native decoder patching,
single-process limiter/shared-store deployment and per-Seller rather than global
capacity remain limits. T40, the Finance locked-recheck gap and previous team
risk decisions are unchanged. No whole-system or absolute upload-security
guarantee is claimed.

Startup-only supplement after the full application run: three real-Waitress
settings tests passed, then a rebuilt isolated stack returned 413 to an
oversized Content-Length **before any body bytes were sent**. The existing
normalized image remained readable and unchanged. Application/image modules
were unchanged; this is the full 1,392-case run plus a three-case supplement,
not a new complete 1,395-case run. Including this supplement there are **1,632
automated passes and 75 live/browser/persistence/transport checks**. The final
code baseline is recorded in the model and archive. Gateway/application body
limits, non-spilling accepted-input thresholds, header/connection bounds and
idle settings are now explicit in `scripts/start.py`.

## December 1 Finance coupon-create revocation correction

The user requested correction of the confirmed in-flight Finance revocation gap
on `codex/secure-product-images`. `marketplace/coupon_routes.py` now locks and
refreshes the current actor with PostgreSQL `FOR NO KEY UPDATE`, then uses the
existing `authorize_account` session/central-policy helper before creation. The
lock is held through commit; if revocation commits first, the POST returns 403
and writes no coupon. If creation holds the lock first, revocation waits for its
transaction. This ordering is the security boundary; it does not undo a committed
coupon. No schema, permission grant or payload change is introduced.

Real PostgreSQL evidence: **133 passed**, including four new parameterized cases
of `tests/test_coupons_postgres.py::test_finance_create_rechecks_after_actor_lock_wait`:
suspension, session-version revocation, Finance-role removal and absolute expiry
while blocked on an independently held account lock. Each proves an actual lock
wait, initial allow/final deny, correct actor ID, 403, no coupon and no
`coupon_created` event. Existing same-account duplicate creates and the unique-index
race remain passing. Both marketplace/gateway migration histories pass upgrade,
drift check and empty-test downgrade/upgrade on disposable databases.

All four new regressions **fail against the original route** (missing actor lock),
and pass with the correction. During development the initial `FOR UPDATE` variant
exposed a foreign-key lock interaction; the final `FOR NO KEY UPDATE` mode preserves
revocation serialization while allowing foreign-key key-share checks. A test
fixture was also corrected to retain a valid role when removing Finance.
These intermediate failures are excluded from the final passing result.

Evidence: `docs/threat_model/evidence/2026-12-01-finance/`, including passing
PostgreSQL JUnit, expected-failing baseline JUnit and source SHA-256 values.
The threat-model follow-up supplements its historical image baseline; it does not
rewrite earlier captured results or imply independent review/latest-head CI.
No destructive test used the running demo databases; no external notification
was sent. Mhamad retains Finance ownership.

Final full backend run: **1,395 passed**, 133 PostgreSQL cases deselected, in 552.47 seconds. Together with the separate 133 passing PostgreSQL cases, **1,528 Python tests passed** on the final application code. CSS generation, dependency consistency, Ruff lint/format and threat-model validation passed. UI code was unchanged; the earlier 108 UI passes are historical, not a fresh run here.

Integration update: authenticated fetch found main 6c52fa7 with Finance PR #34.
The combined branch preserves that merged Finance implementation (FOR SHARE,
current session/central authorization and SQLAlchemy-error rollback), and keeps
both sets of regression tests. The earlier NO KEY UPDATE results above are
historical; current combined-head CI supplies integration validation.

## PR #36 exact body-size boundary correction (December 1)

Corrected Waitress's exclusive size threshold without raising application payload
caps. The wire limit now includes a bounded 64 KiB framing margin plus one byte;
Flask keeps inclusive 3 MiB image / 64 KiB JSON caps. Excessive framing remains
rejected and the private input-spill threshold exceeds the complete wire envelope.

Focused isolated run: **87 passed in 21.77 seconds** across startup/parser,
product-image and gateway suites. Added **21** parameterized cases: both services
accept full-size declared/normally chunked wire payloads; cap-1/cap/cap+1 reaches
the application with correct decoded length; cap+1 returns 413 without a write;
oversized wire envelopes and excessive one-byte chunk framing return 413.
These tests use the pinned real Waitress parser, real image decoding, Flask
handlers and disposable SQLite databases. PostgreSQL/full quality/smoke integration
remains delegated to latest-head CI, not claimed by this focused run.

The separate Codex reviewer inspected the actual fix and Waitress parser/task
behavior, confirmed the original Low finding resolved, and found no new actionable
security/correctness issue. It did not rerun these tests. Contracts/security/model
source and PDF distinguish wire buffering from payload caps and retain historical
results. PR #36 records current-head CI and review; no merge performed.

## List pagination (December 1, 2026)

The project brief says the Finance Officer "views all payments". Before this change the
Finance payment list, Buyer order history and Seller order history returned only the
first 100 rows by ID. They now share one keyset format (`marketplace/pagination.py`,
contract in CONTRACTS.md): `?limit=` 1-100 and `?after=<last id>`, answered with
`{"items": [...], "next_after": ...}`. The `/orders` and `/seller/orders` pages show a
"Next orders" link. Implemented by Mhamad for all three lists at the team's request;
Nour (Buyer orders) and Roua (Seller orders) review their lists in the PR.

| Threat | Attack or request | Expected safe outcome | Named tests |
| --- | --- | --- | --- |
| Finance "view all payments" | 150 payments | Two pages (100 + 50); every payment once, in ID order | `test_coupons.py::test_finance_reaches_every_payment_page_by_page`, `test_page_size_and_an_exact_last_page` |
| T01, T25 | Buyer or Seller pages past 100 orders; another user's order ID as `after` | Every owned order once; never a foreign order; the foreign ID is only a position | `test_order_pagination.py::test_every_owned_order_is_reachable_and_no_foreign_one_appears`, `test_a_foreign_order_id_as_cursor_reveals_nothing` |
| T05, T14 | `limit=0`, `101`, `1.5`, `true`, `007`, a malformed or injected `after`, a repeated parameter | 422 `validation_error`; nothing listed | `test_coupons.py::test_invalid_page_requests_are_rejected`, `test_order_pagination.py::test_bad_page_parameters_are_rejected` |
| T06 | A wrong role or a visitor sends valid or invalid page parameters to any of the three lists | 403 or 401 from the central guard before any page parsing, never 422 | `test_coupons.py::test_page_parameters_never_bypass_the_finance_role`, `test_order_pagination.py::test_page_parameters_never_bypass_the_role` |
| Consistency | A payment committed while Finance is between pages | No row already shown repeats; every row after the cursor is reached. IDs are random, so a row inserted below the cursor appears only in a new walk from the first page | `test_coupons.py::test_a_new_payment_between_pages_never_repeats_a_seen_row` |

The existing owner-filter tests still prove that only 100 owned rows are loaded per page;
the "next page?" check is an `EXISTS` query that loads no extra row. Product lists stay
capped at 100.

### Hosted signup verification (T15, T26)

The hosted signup tests cover code delivery requests, browser binding, expiry, guessing limits, and creation of a signed-in Buyer only after verification. Local coursework registration continues to use the original signup contract.
