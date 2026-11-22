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
| A14 | Feature | Concurrent PostgreSQL last-unit checkouts: at most one Paid, stock never negative | Roua/Abd Rahman; tests/test_checkout_postgres.py with contract fakes; re-run with Roua's module |
| A15 | Feature | Concurrent PostgreSQL last coupon use and same-buyer use: no over-redemption | Mhamad/Abd Rahman; REAL coupon module (inventory/gateway still fakes): two-buyer last-use and one-buyer two-key races in tests/test_checkout_postgres.py; eight-way cap and same-code races, preview-never-reserves and Finance duplicate-code races in tests/test_coupons_postgres.py. Final rerun with Roua's and Nour's modules pending |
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
