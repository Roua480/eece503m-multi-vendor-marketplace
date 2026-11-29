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
| Joud | Accounts, Admin, sessions and Buyer checkout UI, including optional SMS/phone eligibility and the shared threat-model addendum (AI-assisted), merged in PR #12. Final locked account/session denial audit merged in PR #14. Buyer recovery retains dispatched keys through uncertainty/reload, permits correction only after durable retirement proof, and offers unused-key closure for guard rejections (PR #19, using Abd Rahman's lease/retirement work). Successful and stored checkout order fields are validated before enabling a new purchase (PR #22). Existing Admin self-suspension safeguard has T41 evidence. | [PR #12](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/12); [PR #14](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/14); [PR #19](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/19); [PR #22](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/22); [final evidence index](ACCEPTANCE.md#joud-final-accountsession-and-checkout-evidence-november-29-2026) |
| Roua | Product APIs, inventory helpers and Seller order/shipping backend, with ownership, verification, validation, row-lock and audit tests; existing backend evidence is recorded in ACCEPTANCE.md. Seller products and orders pages, safe draft/edit/publish/shipping forms, escaping and controller tests added on `codex/roua-seller-ui` (AI-assisted; not yet merged). | `marketplace/product_routes.py`, `marketplace/services/inventory.py`, `marketplace/seller_order_routes.py`, `marketplace/seller_pages.py`; `tests/test_seller_pages.py`, `tests/seller_ui.test.cjs`; ACCEPTANCE.md |
| Abd Rahman | Checkout coordinator (strict input, server pricing/discount math, buyer-scoped idempotency, locked P3 recheck, payment binding checks, Paid/Failed orders, single-commit transaction, post-commit audit), checkout route, integration + PostgreSQL concurrency tests, checkout/inventory/order-workflow threat model and attack demo; T12/T40 charge-without-order recovery fix with durable request binding after Nour's review; creator lease and key retirement after Nour's November 27 cross-owner finding (AI-assisted) | PR #4 (checkout); recovery PR #15; lease PR; ACCEPTANCE.md "Checkout recovery after a rolled-back charge"; docs/threat_model/checkout_member4.md |
| Mhamad | Coupon service (`quote_coupon`/`redeem_coupon` used by checkout: UTC validity window, global cap, once-per-Buyer, half-up percentage and capped discounts, conditional redemption, audit after commit), Finance coupon creation and payment list APIs, Buyer coupon preview with per-IP and per-Buyer limits, SQLite and PostgreSQL concurrency tests, switched checkout's coupon port from fakes to the real module (AI-assisted) | PR #8; `tests/test_coupons.py`, `tests/test_coupons_postgres.py` |
| Nour | Buyer order history, details, delivery and rendered orders page (W3/W5, AI-assisted). Added HTTP, rendering, browser-controller and PostgreSQL security tests plus threat evidence. Implemented on `nour/buyer-orders`. Nour reported the separate review complete, with PR readiness subject to CI. | `marketplace/buyer_order_routes.py`, `tests/test_buyer_orders.py`, `tests/test_buyer_orders_postgres.py`, `tests/buyer_orders_ui.test.cjs`, [acceptance evidence](ACCEPTANCE.md#buyer-orders-and-delivery-evidence-nour-w3w5) |
| Nour | W1/W2 gateway charging, persisted payload-bound retries, verified marketplace client and real-gateway integration tests against the merged Buyer and checkout recovery changes. Added combined PostgreSQL coverage for the lease/retirement follow-up, including fencing after a peer charge, bounded waits, and failed retirement recovery. Abd Rahman and Joud own the merged checkout and UI controls. | `gateway/__init__.py`, `marketplace/services/gateway_client.py`, `tests/test_gateway_postgres.py`, [acceptance evidence](ACCEPTANCE.md#nour-payment-gateway-and-client) and [combined verification](ACCEPTANCE.md#w1w2-on-merged-prs-1821) |

The supplied planning documents are retained as sources. Record their author's
planning contribution before final submission. AI assistance is permitted by the
brief, and the team remains responsible for correctness and interview understanding.
