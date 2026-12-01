# Team contributions

This file records what each of the six members actually built, as merged into `main`.
Test evidence per feature is in [ACCEPTANCE.md](ACCEPTANCE.md). Pull request numbers refer to
`github.com/Roua480/eece503m-multi-vendor-marketplace`.

## Summary

| Member | Area | Main code | Merged pull requests |
| --- | --- | --- | --- |
| Joud | Accounts, sessions, Admin operations, Buyer checkout and account pages, phone verification, product images | `marketplace/accounts.py`, `auth.py`, `phone.py`, `product_images.py`, `assets/accounts.js` | #12, #14, #19, #22, #28, #36 |
| Zakaria | Project starter (including the public catalog routes, session foundation and signed payment protocol), central RBAC + ABAC policy, audit logging, startup, CI, cross-feature integration | `marketplace/policy.py`, `audit.py`, `config/authorization.yaml`, `shared/payments.py`, `scripts/dev.py`, `.github/workflows/ci.yml` | #1, #2, #3, #6, #13, #27, #30, #32 |
| Roua | Seller products, Seller orders and shipping, inventory, Seller pages, storefront design, catalog visibility for suspended Sellers | `marketplace/product_routes.py`, `seller_order_routes.py`, `seller_pages.py`, `services/inventory.py`, templates | #7, #9, #10, #11, #20, #24, #25, #31, #38, #39 |
| Abd Rahman | Checkout transaction, pricing, idempotency and recovery, marketplace migrations, final integration | `marketplace/services/checkout.py`, `checkout_input.py`, `pricing.py`, `checkout_routes.py` | #4, #15, #18, #21, #23, #26, #29 |
| Mhamad | Coupons, Finance APIs, Buyer coupon preview | `marketplace/services/coupons.py`, `coupon_routes.py` | #8, #34, #37 |
| Nour | Payment gateway charge handling, verified gateway client, Buyer orders and delivery | `gateway/__init__.py` (charge endpoint), `marketplace/services/gateway_client.py`, `buyer_order_routes.py` | #16, #17, #33 |

## Joud — accounts, sessions, Admin and Buyer checkout interface

- **Accounts and Admin API (PR #12).** Buyer-only registration with a strict field
  allow-list, password change, Seller application, and the Admin operations: replacing
  the default credentials, verifying Sellers, suspending and reactivating accounts.
  An Admin cannot suspend their own account (T41).
- **Session security (PR #12).** Sessions expire after eight hours, logout revokes every
  session of the account including copied cookies, and password change, Admin bootstrap
  and suspension invalidate older sessions. Login is limited per IP and per account.
- **Buyer checkout interface (PRs #12, #19, #22).** The checkout page and its browser
  controller: product selection, coupon check, payment, and a recovery flow that keeps an
  unresolved payment key, allows a correction only after the server proves the key was
  retired, and validates the returned order before enabling a new purchase. PR #19 also
  added the server endpoint `POST /api/checkout/retire`, which permanently closes an
  unused checkout key, built on Abd Rahman's lease and retirement work.
- **Final denial audit (PR #14).** A shared helper rechecks the locked account and
  session before every account write and logs exactly one final denial.
- **Optional phone verification (PR #12).** SMS verification and a one-redemption-per-
  verified-phone coupon rule, off by default, as a partial mitigation of multi-account
  coupon farming (T27).
- **Product images (PR #36).** Optional product photos: uploads are decoded and
  re-encoded to a bounded JPEG with metadata removed, size, pixel, rate and per-Seller
  quota limits apply, and reads follow product visibility (T43, migration 0006).
- **Tests.** `tests/test_accounts.py`, `test_account_hardening.py`,
  `test_account_review_regressions.py`, `test_account_denial_audit.py` and its PostgreSQL
  variant, `test_phone_verification.py`, `test_product_images.py` and its PostgreSQL
  variant, `test_checkout_retirement_postgres.py`, `test_checkout_retirement_ui_contract.py`,
  `test_checkout_review_regressions.py`, `test_startup_limits.py`, `account_ui.test.cjs`,
  and the shared-phone race case in `test_coupons_postgres.py`.
- **Security document.** Co-author of the threat model; requested its 30 November
  reconciliation against the code and test results (AI-assisted). Threats covered: T06,
  T07, T13, T15, T17, T27, T41, T43.

## Zakaria — central authorization, audit, startup and integration

- **Project starter (PRs #1, #2).** The two Flask application factories, Docker Compose
  with separate databases, the one-command `scripts/dev.py`, start, migrate and smoke
  scripts, the initial schema with its role-separation constraints, both Alembic
  histories, the demo seed, the CI workflow (`quality`, `postgres`, `compose-smoke`),
  the foundation tests, and the first version of the shared contracts and the OpenAPI
  file. The starter also contained the public catalog, search and product-view routes,
  the login, logout, CSRF and current-user session foundation, the authenticated gateway
  skeleton, and the signed payment-result protocol (`shared/payments.py`: canonical
  request hash, HMAC-SHA256 signing and verification) that the gateway and checkout use.
- **Central policy module (PRs #1, #3).** `marketplace/policy.py` evaluates RBAC and then the
  ABAC policies P1 to P4 for every route through one guard. The permission matrix and
  the policy assignments are in `config/authorization.yaml`. Unknown routes are denied,
  a denial overrides a permit, and a policy error denies.
- **Audit logging (PRs #1, #3).** `marketplace/audit.py`: allow-listed JSON events with
  a request ID, extended in PR #3 with typed, validated event helpers; every
  authorization decision is logged with the policy that decided it.
- **Hardening across merged features (PR #13).** Rechecks bind the signed session to the
  freshly loaded actor, the configuration loader rejects ambiguous files, and PostgreSQL
  tests cover session expiry during lock waits on the merged features.
- **Rate limits before policy (PR #27).** Login, checkout and coupon-check budgets also
  count requests that the guard or CSRF check rejects.
- **Tests.** `tests/test_policy.py`, `test_authorization_matrix.py`,
  `test_authorization_routes.py`, `test_authorization_postgres.py`, `test_audit.py`,
  `test_policy_integration_hardening.py`, `test_section2_real_features.py`,
  `test_section2_integration_postgres.py`, `test_section2_limiter.py`, `test_contract.py`,
  `test_http.py`, `test_constraints.py`, `test_payments.py`, `test_postgres.py`.
- **Security document.** The earlier lecture-based threat model (PR #6, replaced by the
  agreed v2), the Section 2 integration evidence (PR #30) and the combined T42 rehearsal
  record (PR #32). Threats covered: T01 to T06, T16, T17, and the limiter side of T15
  and T26.

## Roua — Seller features, inventory and storefront

- **Inventory service (PR #9).** `load_checkout_products` and `decrement_stock`: product
  rows are locked in sorted order and stock is decremented conditionally, so two buyers
  cannot both take the last item (T09).
- **Seller product API (PR #10).** List, create, edit and publish own products with
  strict fields. Creation always stores a Draft; publishing requires a verified Seller
  (P2); every write rechecks ownership (P1) on locked rows and is audited.
- **Seller order API (PR #11).** Own-order list and detail, and an atomic Paid to Shipped
  transition with a tracking number that cannot be repeated (P4).
- **Seller pages (PR #20).** `/seller` and `/seller/orders` with their browser controller:
  draft creation, editing, publishing and shipping forms, with stored text escaped.
- **Storefront design (PRs #24, #25).** The Souq redesign shared by all pages: layout,
  catalog, sign-in, registration, checkout, account and order templates, with styles
  served locally and no CDN.
- **Suspended Sellers (PR #31).** Products of a suspended Seller disappear from the
  catalog, search, product views and the checkout page's product selection (the catalog
  half of T42).
- **Tests.** `tests/test_inventory.py` (including its PostgreSQL race cases),
  `test_product_api.py` and `test_seller_orders.py` with their PostgreSQL variants,
  `test_seller_pages.py`, `test_catalog_seller_suspension.py`, `test_souq_presentation.py`,
  `test_souq_review_corrections.py`, `test_account_page.py`, `seller_ui.test.cjs`,
  `souq_theme.test.cjs`.
- **Security document.** Co-author of the threat model v2 (PR #7), its final PDF build
  (PR #38), and the submission status and Docker validation record (PR #39). Threats
  covered: T01, T02, T04, T09, T14, T20, T25, T42.

## Abd Rahman — checkout and payment transaction

- **Checkout coordinator (PR #4).** Strict request parsing, server-side prices, discounts
  and totals in integer cents, one seller per order, a second P3 check on locked rows,
  verification of the gateway result against the server's own amount, currency, key and
  request hash, Paid and Failed orders, and one commit for the whole checkout. Stock and
  coupon use change only when the payment is approved.
- **Idempotency and recovery (PRs #15, #18, #21).** Checkout keys are scoped to the
  buyer and bound to the request, so a retry returns the same order without a second
  charge. A charge that succeeded before a marketplace failure is recovered on retry.
  A creator lease, a fencing token and permanent key retirement prevent a concurrent
  duplicate from charging (T12, T40; migrations 0004 and 0005, deployment rule in PR #23).
- **Final integration (PR #26).** Verification with all real modules: the real-gateway
  scenario test, the live attack script and a browser check. This run found the
  rate-limit ordering issue that PR #27 fixed.
- **Suspended Sellers at checkout (PR #29).** Checkout refuses products of a Seller
  suspended after the page was loaded (the checkout half of T42).
- **Marketplace migrations.** Wrote migrations 0004 and 0005 and was the team's
  coordinator for the marketplace migration history.
- **Tests and tools.** `tests/test_checkout.py`, `test_checkout_money_and_input.py`,
  `test_checkout_postgres.py`, `test_checkout_recovery.py`,
  `test_checkout_seller_suspension.py`, `test_w4_real_gateway_postgres.py`;
  `scripts/attack_checkout.py`.
- **Security document.** The checkout, inventory and order-workflow threat analysis
  (PR #4), integrated into the threat model; the original report is in git history.
  Threats covered: T03, T08 to T12, T18 to T21,
  T40, T42.

## Mhamad — coupons and Finance

- **Coupon service (PR #8).** `quote_coupon` and `redeem_coupon`, called by checkout: the
  validity window in UTC, the global usage cap, one use per Buyer, percentage discounts
  rounded half up to the cent, and discounts capped at the subtotal. Eligibility is
  decided under a row lock before the charge, and a use is recorded only for an approved
  payment, so two checkouts cannot both take a coupon's last use (T10, T19, T20). The
  same PR switched checkout and its tests from the coupon test fakes to this module.
- **Finance API (PR #8).** Coupon creation with strict input and UTC timestamps, and the
  payment list, which returns amounts and IDs only, with no buyer contact data (T25).
  Only the Finance Officer role is granted these actions.
- **Coupon preview (PR #8).** Buyers see the discounted total before paying. The preview
  uses checkout's rules, never reserves a use, and is rate-limited per IP and per Buyer
  against code guessing (T15).
- **Finance actor recheck (PR #34).** Coupon creation locks the Finance Officer's account
  row and repeats the session and role check before writing, so a suspension or session
  revocation that lands mid-request is honoured and logged once (T06, T07, T16).
- **List pagination (PR #40).** The shared page format (`marketplace/pagination.py`:
  `?limit=` and `?after=`, answered with `next_after`) so the Finance Officer can view all
  payments, not only the first 100. At the team's request the same change paginated
  Nour's Buyer order history and Roua's Seller order history and pages. Each page is still
  capped at 100, the owner filter applies on every page, and a foreign cursor reveals
  nothing (T01, T25).
- **Tests.** `tests/test_coupons.py` and `tests/test_coupons_postgres.py`, including
  eight-way PostgreSQL races for the last coupon use and real lock-wait cases.
- **Security document.** Co-author of the threat model v2; corrected its Finance status
  after PR #34 (PR #37). Threats covered: T10, T15, T16, T19, T20, T25, T27.

## Nour — payment gateway and Buyer orders

- **Payment gateway charge handling (PR #17).** Implemented the gateway's business
  endpoint on the starter's authenticated skeleton and signed-result protocol: it
  approves `TEST-APPROVE` and declines `TEST-DECLINE`, stores both outcomes under a
  unique idempotency key bound to the request hash, returns the same signed result for a
  repeated identical request, refuses a repeated key with a different request, and
  parses its JSON input strictly.
- **Verified gateway client (PR #17).** The marketplace side of the exchange
  (`marketplace/services/gateway_client.py`): it sends the charge and accepts the result
  only after the signature and the request bindings verify, so a forged or replayed
  approval cannot produce a Paid order (T11, T18).
- **Buyer orders and delivery (PR #16).** Buyer order history and detail through the API
  and the `/orders` page, and delivery confirmation, which moves an order from Shipped
  to Delivered under row locks with ownership (P1) and state (P4) checks and an audit
  event.
- **Cross-owner review.** Nour's 27 November finding on checkout retries led to the
  creator-lease and key-retirement work in PRs #18 and #21.
- **Tests.** `tests/test_gateway.py`, `test_gateway_client.py`, `test_gateway_postgres.py`
  (real HTTP between the services, contention and recovery), `test_buyer_orders.py`,
  `test_buyer_orders_postgres.py`, `buyer_orders_ui.test.cjs`.
- **Security document.** Final gateway and Buyer-order evidence (PR #33). Threats
  covered: T01, T04, T11, T12, T16, T18, T25, T40.

## Shared work

- **Threat model.** The agreed [Marketplace Threat Model v2](threat_model/Marketplace_Threat_Model_v2.html)
  is joint work by Roua, Mhamad and Joud: the threat analysis, controls and guidance are
  theirs together, and uploading or rebuilding the document does not imply sole
  authorship. Every member supplied the code, tests and evidence for the threats in
  their own area, and the traceability section names the owner of each control.
- **Integration.** The features meet at agreed interfaces in
  [CONTRACTS.md](CONTRACTS.md): checkout (Abd Rahman) calls the inventory service (Roua),
  the coupon service (Mhamad) and the gateway client (Nour) inside one transaction; every
  route goes through the policy and audit modules (Zakaria); and the account and session
  helpers (Joud) are reused by the other members' handlers for their locked rechecks.
- **Reviews.** The team's workflow was a self-review plus a separate AI diff review of
  each feature pull request; the outcomes are recorded in the pull requests and in
  [ACCEPTANCE.md](ACCEPTANCE.md).
- **Planning documents.** `Pre-Implementation_Agreements.docx` (its file properties name
  Roua as the author) and `EECE503M_Marketplace_Team_Plan_Updated.docx` were added with
  the starter in PR #1 as the team's planning sources. They are not part of the final
  tree and remain in git history.

## AI assistance

The assignment permits AI tools. Members used AI coding assistants for implementation,
tests and documentation. Each member reviewed and tested the work in their area, is
responsible for its correctness, and can explain it and the overall system.
