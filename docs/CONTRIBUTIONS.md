# Contribution record

Keep actual contributions distinct from planned assignments in OWNERSHIP.md. Each
member updates their row with merged PRs, implemented features, tests and security
documentation. Everyone must be able to explain their code and the overall system.

## Shared team contribution

The agreed [Marketplace Threat Model v2](threat_model/Marketplace_Threat_Model_v2.pdf)
is shared work by Roua, Mhamad and Joud. Its threat
analysis, controls and implementation guidance are their joint contribution, separate
from the individual implementation contributions below. Uploading the agreed
document on behalf of the team does not imply sole authorship.

## Individual contributions

| Member | Actual contribution recorded so far | Evidence |
| --- | --- | --- |
| Zakaria | Coordinated the AI-assisted starter and Section 2 policy/audit work; prepared the earlier shared lecture-based model and handoff (merged in PR #6, superseded by the agreed v2 PDF), preserving feature-owner contributions. November 23: central configuration/audit/session-recheck hardening and actual merged-feature policy/audit integration evidence, including PostgreSQL expiry lock waits | Bootstrap PR #1; docs/VALIDATION.md; docs/AUTHORIZATION_AUDIT.md; docs/SECTION2_INTEGRATION.md; PR #6 (historical model) |
| Joud | Implemented registration/password/seller application, Admin bootstrap/verification/suspension/reactivation, registration and Buyer checkout UI, account security tests and browser-controller tests, session/logout/throttling/lockout hardening, review regressions, SMS verification adapter/UI and optional cross-account phone coupon eligibility (AI-assisted; unmerged branch) | marketplace/accounts.py; tests/test_accounts.py; tests/account_ui.test.cjs; docs/JOUD_VALIDATION.md. PR/merge evidence pending |
| Roua | Feature implementation not recorded yet | Add merged catalog/Seller/stock PRs |
| Abd Rahman | Checkout coordinator (strict input, server pricing/discount math, buyer-scoped idempotency, locked P3 recheck, payment binding checks, Paid/Failed orders, single-commit transaction, post-commit audit), checkout route, integration + PostgreSQL concurrency tests, checkout/inventory/order-workflow threat model and attack demo (AI-assisted) | Checkout PR (add link after merge); docs/threat_model/checkout_member4.md |
| Mhamad | Coupon service (`quote_coupon`/`redeem_coupon` used by checkout: UTC validity window, global cap, once-per-Buyer, half-up percentage and capped discounts, conditional redemption, audit after commit), Finance coupon creation and payment list APIs, Buyer coupon preview with per-IP and per-Buyer limits, SQLite and PostgreSQL concurrency tests, switched checkout's coupon port from fakes to the real module (AI-assisted) | PR #8; `tests/test_coupons.py`, `tests/test_coupons_postgres.py` |
| Nour | Feature implementation not recorded yet | Add merged gateway/Buyer-order PRs |

The supplied planning documents are retained as sources. Record their author's
planning contribution before final submission. AI assistance is permitted by the
brief, and the team remains responsible for correctness and interview understanding.
