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

November 30: Joud requested an AI-assisted final threat-model reconciliation.
The PDF/source now link the shared full-main rerun to actual control code,
named passing tests and owners, with corrected transport flows, decision states
and final references. This evidence/documentation work preserves the shared
authorship above and each member's implementation contributions below; it does
not imply teammate approval or acceptance of the remaining risks.

## Individual contributions

December 1 user-authorized image extension (Joud, AI-assisted, local branch):
optional product-image upload/replace/remove UI, bounded canonical JPEG storage
and serving, real decoder validation/metadata removal, P1/P2/session/CSRF checks,
quota/rate limits, migration 0006 and security/concurrency/browser regressions.
Roua's product/Seller ownership and previous contributions remain unchanged;
this is not a claim that the branch has been merged or reviewed independently.

| Member | Actual contribution recorded so far | Evidence |
| --- | --- | --- |
| Zakaria | Coordinated the AI-assisted starter and Section 2 policy/audit work; prepared the earlier shared lecture-based model and handoff (merged in PR #6, superseded by the agreed v2 PDF), preserving feature-owner contributions. November 23: central configuration/audit/session-recheck hardening and actual merged-feature policy/audit integration evidence, including PostgreSQL expiry lock waits | Bootstrap PR #1; docs/VALIDATION.md; docs/AUTHORIZATION_AUDIT.md; docs/SECTION2_INTEGRATION.md; PR #6 (historical model) |
| Joud | Accounts, Admin, sessions and Buyer checkout UI, including optional SMS/phone eligibility and the shared threat-model addendum (AI-assisted), merged in PR #12. Final locked account/session denial audit merged in PR #14. Buyer recovery retains dispatched keys through uncertainty/reload, permits correction only after durable retirement proof, and offers unused-key closure for guard rejections (PR #19, using Abd Rahman's lease/retirement work). Successful and stored checkout order fields are validated before enabling a new purchase (PR #22). Existing Admin self-suspension safeguard has T41 evidence. | [PR #12](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/12); [PR #14](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/14); [PR #19](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/19); [PR #22](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/22); [final evidence index](ACCEPTANCE.md#joud-final-accountsession-and-checkout-evidence-november-29-2026) |
| Roua | Product APIs, inventory helpers and Seller order/shipping backend, with ownership, verification, validation, row-lock and audit tests; existing backend evidence is recorded in ACCEPTANCE.md. Seller products and orders pages, safe draft/edit/publish/shipping forms, escaping and controller tests merged in PR #20; Souq integration and storefront polish in #24/#25. November 29: T42 current-DB catalog/search/direct-product visibility and checkout selection, visibility tests and integration documentation in [PR #31](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/31) (AI-assisted; fresh independent Codex review found no actionable findings). Abd Rahman owns checkout enforcement and original checkout tests, merged separately in PR #29. | `marketplace/product_routes.py`, `marketplace/services/inventory.py`, `marketplace/seller_order_routes.py`, `marketplace/seller_pages.py`; `tests/test_seller_pages.py`, `tests/seller_ui.test.cjs`; ACCEPTANCE.md |
| Abd Rahman | Checkout coordinator (strict input, server pricing/discount math, buyer-scoped idempotency, locked P3 recheck, payment binding checks, Paid/Failed orders, single-commit transaction, post-commit audit), checkout route, marketplace migration coordination, integration and PostgreSQL concurrency tests, checkout/inventory/order-workflow threat model and live attack script. T12/T40 charge-without-order recovery with durable request binding (after Nour's review); creator lease, fencing token and permanent key retirement (after Nour's November 27 cross-owner finding and two independent reviews); deployment rule for migration 0005; final W4 verification with all real modules (real-gateway Section 2 test, 27/27 live attack checks, browser check), which found the rate-limit ordering issue fixed in #27; T42 checkout protection for suspended Sellers, agreed with Roua (AI-assisted) | PRs #4, #15, #18, #21, #23, #26 and the T42 checkout PR; migrations 0004/0005; `marketplace/services/checkout.py`, `marketplace/checkout_routes.py`, `tests/test_checkout*.py`, `tests/test_w4_real_gateway_postgres.py`, `scripts/attack_checkout.py`; ACCEPTANCE.md sections "Checkout recovery after a rolled-back charge", "Checkout attempt lease and key retirement", "W4 final verification with all real modules", "T42 checkout protection for suspended Sellers"; docs/threat_model/checkout_member4.md |
| Mhamad | Coupon service (`quote_coupon`/`redeem_coupon` used by checkout: UTC validity window, global cap, once-per-Buyer, half-up percentage and capped discounts, conditional redemption, audit after commit), Finance coupon creation and payment list APIs, Buyer coupon preview with per-IP and per-Buyer limits, SQLite and PostgreSQL concurrency tests, switched checkout's coupon port from fakes to the real module (AI-assisted). Section 2 follow-up: Finance coupon creation rechecks the freshly locked actor's session, suspension and Finance role before writing, with a revoked-session regression test and PostgreSQL lock-wait tests (AI-assisted; separate AI review found no blockers). December 1: shared list pagination (`marketplace/pagination.py`) for Finance payments, and, at the team's request, Buyer order history (Nour's list) and Seller order history and page (Roua's list), with tests past 100 rows (AI-assisted) | PR #8, [PR #34](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/34); `tests/test_coupons.py`, `tests/test_coupons_postgres.py` |
| Nour | **W3/W5, merged in PR #16 (AI-assisted).** Implemented Buyer-scoped order history and details, the rendered orders page, and audited Shipped-to-Delivered confirmation. Added HTTP, rendering, browser-controller and PostgreSQL delivery tests. The separate review and follow-up found no blockers, and PR CI passed. | [PR #16](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/16), [Buyer feature and delivery tests](ACCEPTANCE.md#buyer-orders-and-delivery-evidence-nour-w3w5), [review and final validation](ACCEPTANCE.md#nour-final-submission-evidence) |
| Nour | **W1/W2, merged in PR #17 (AI-assisted).** Implemented authenticated charging, persisted approvals and declines, signed responses, payload-bound retries, and the marketplace client that verifies signatures and request bindings. Added real HTTP/PostgreSQL coverage for contention, recovery, retirement fencing and the payment-to-delivery lifecycle. The independent combined review confirmed resolution of the duplicate-charge blocker, and latest-head and post-merge CI passed. Abd Rahman owns checkout and W4. Joud owns the recovery UI. | [PR #17](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/17), [gateway tests](ACCEPTANCE.md#nour-payment-gateway-and-client), [review and final validation](ACCEPTANCE.md#nour-final-submission-evidence), [Abd Rahman's W4 PR #26](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/26) |

The supplied planning documents are retained as sources. Record their author's
planning contribution before final submission. AI assistance is permitted by the
brief, and the team remains responsible for correctness and interview understanding.
