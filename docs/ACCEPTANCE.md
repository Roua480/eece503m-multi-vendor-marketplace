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
