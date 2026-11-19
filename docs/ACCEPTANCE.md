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
| A07 | Feature | Register only Buyer, seller application keeps Buyer, staff separation | Joud; tests/test_accounts.py, docs/JOUD_VALIDATION.md (local compatibility evidence; supported-runtime/PG verification pending) |
| A08 | Feature | Admin must replace BOTH defaults; suspension kills existing sessions immediately | Joud; tests/test_accounts.py, docs/JOUD_VALIDATION.md (local compatibility evidence; supported-runtime/PG verification pending) |
| A09 | Feature | Seller draft/edit/publish and own-order access; cross-owner calls denied | Roua |
| A10 | Feature | Server totals, strict quantities, single seller, unknown fields rejected | Abd Rahman; tests/test_checkout.py, tests/test_checkout_money_and_input.py |
| A11 | Feature | Approval Paid; decline Failed with unchanged stock/coupon; invalid signature never Paid | Abd Rahman/Nour; coordinator side in tests/test_checkout.py (real gateway Pending) |
| A12 | Feature | Percentage half-up rounding, fixed cap, UTC boundaries, expiry, global cap, once per buyer | Mhamad |
| A13 | Feature | Same checkout retry yields same order/charge; different payload same key gives 409 | Abd Rahman/Nour; tests/test_checkout.py, tests/test_checkout_postgres.py (real gateway Pending) |
| A14 | Feature | Concurrent PostgreSQL last-unit checkouts: at most one Paid, stock never negative | Roua/Abd Rahman; tests/test_checkout_postgres.py with contract fakes; re-run with Roua's module |
| A15 | Feature | Concurrent PostgreSQL last coupon use and same-buyer use: no over-redemption | Mhamad/Abd Rahman; two-buyer last-use and one-buyer two-key races in tests/test_checkout_postgres.py; re-run with Mhamad's module |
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

Buyer checkout-controller evidence: `node --test tests/account_ui.test.cjs` covers
minimal request fields, CSRF, single-seller/quantity checks, same-key retries after
reload, and unavailable integration messaging. DOM/HTTP doubles are not a live
browser/payment demo; A18 remains integration-dependent.

Account security addendum: `tests/test_account_hardening.py` covers copied-cookie
logout revocation, absolute session expiry, distributed-source guessing, Admin
self-suspension, field tampering, page escaping and secure cookie configuration.
It includes a dedicated PostgreSQL cross-instance revocation test. See
[ACCOUNT_SECURITY_REVIEW.md](ACCOUNT_SECURITY_REVIEW.md) for actual execution
evidence and limits; account hardening does not close real payment integration.
