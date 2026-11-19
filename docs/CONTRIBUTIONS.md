# Contribution record

Keep actual contributions distinct from planned assignments in OWNERSHIP.md. Each
member updates their row with merged PRs, implemented features, tests and security
documentation. Everyone must be able to explain their code and the overall system.

| Member | Actual contribution recorded so far | Evidence |
| --- | --- | --- |
| Zakaria | Coordinated the AI-assisted starter and Section 2 policy/audit work; prepared shared lecture-based DFDs, STRIDE/privacy analysis, four attack trees, threat/evidence records and named team handoff, preserving feature-owner contributions | Bootstrap PR #1; docs/VALIDATION.md; docs/AUTHORIZATION_AUDIT.md; docs/SECURITY.md |
| Joud | Implemented registration/password/seller application, Admin bootstrap/verification/suspension/reactivation, registration and Buyer checkout UI, account security tests and browser-controller tests, Word-model session/logout/throttling/lockout hardening and regression coverage (AI-assisted; unmerged branch) | marketplace/accounts.py; tests/test_accounts.py; tests/account_ui.test.cjs; docs/JOUD_VALIDATION.md. PR/merge evidence pending |
| Roua | Feature implementation not recorded yet | Add merged catalog/Seller/stock PRs |
| Abd Rahman | Checkout coordinator (strict input, server pricing/discount math, buyer-scoped idempotency, locked P3 recheck, payment binding checks, Paid/Failed orders, single-commit transaction, post-commit audit), checkout route, integration + PostgreSQL concurrency tests, checkout/inventory/order-workflow threat model and attack demo (AI-assisted) | Checkout PR (add link after merge); docs/threat_model/checkout_member4.md |
| Mhamad | Feature implementation not recorded yet | Add merged Finance/coupon PRs |
| Nour | Feature implementation not recorded yet | Add merged gateway/Buyer-order PRs |

The supplied planning documents are retained as sources. Record their author's
planning contribution before final submission. AI assistance is permitted by the
brief, and the team remains responsible for correctness and interview understanding.
