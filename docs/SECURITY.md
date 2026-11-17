# Threat model and implementation traceability

This is the initial threat register. It is not a claim that unfinished features are
secure. Each owner replaces Pending evidence with actual code/test links as work lands.

## Assets and trust boundaries

Assets: credentials/sessions, role/verification attributes, inventory, coupons and
usage, order identity/state, payment authenticity, idempotency bindings, audit records.
Browser input is untrusted. Marketplace resolves user/resource attributes from its
database. Gateway is a separate authenticated service with a separate database.
Database credentials and protocol keys remain in server environment variables.
Local Compose is a development environment, not a public HTTPS production deployment.

## Threat register

| ID | Threat and affected feature | Control | Implementation/evidence | Owner |
| --- | --- | --- | --- | --- |
| T01 | Buyer changes order/product ID to access another owner's data | Central P1 + owner-filtered lists | `tests/test_authorization_routes.py`: buyer/seller order gates load real DB owners; final list filtering/feature handlers Pending | Zakaria + route owners |
| T02 | Unverified Seller publishes via direct request | P2; draft-only create, separate publish action | `tests/test_authorization_routes.py`: forged verification denied, DB verification changes apply to current session; real publish handler Pending | Zakaria/Roua |
| T03 | Buyer+Seller purchases own listing | Role union plus P3; locked recheck | `tests/test_authorization_matrix.py`, `tests/test_authorization_routes.py`; checkout: `services/checkout.py::_locked_checkout` re-runs `authorize` on locked rows, `tests/test_checkout.py::test_draft_and_self_purchase_are_denied_by_policy`, `::test_policy_is_rechecked_on_locked_rows` | Zakaria/Abd Rahman |
| T04 | User skips/repeats order state | P1/P4 and conditional locked update | Route gates test all four states/wrong owners; `tests/test_authorization_postgres.py` tests refreshed locked state; real shipping/delivery writes Pending | Zakaria/Roua/Nour |
| T05 | New route or policy error bypasses permissions | Global guard, missing grants deny, errors fail closed | `tests/test_http.py`, `tests/test_authorization_matrix.py`, `tests/test_authorization_routes.py`: every policy error denies/logs; full role/action/config checks | Zakaria |
| T06 | Role or verification spoofed in browser | Server-loaded attributes, registration allowlist | Route tests reject body/query/session role claims and tampered cookies, observe DB role changes; registration tests Pending | Zakaria/Joud |
| T07 | Suspended/stolen old session remains usable | DB suspension + version check each request | Session foundation tests; Admin suspension endpoint Pending | Joud |
| T08 | Forged prices/negative/fractional quantities | Exact request schemas, strict integers, server calculations | `services/checkout_input.py`, `services/pricing.py`; `tests/test_checkout.py` (client money/status fields, quantities), `tests/test_checkout_money_and_input.py` | Abd Rahman |
| T09 | Concurrent overselling | Product locks, ordered lock acquisition, bounded updates | Coordinator: sorted IDs, expired identity map, exact-once decrement check; `tests/test_checkout_postgres.py::test_two_buyers_racing_for_the_last_unit_produce_one_paid_order` (contract fakes; re-run with Roua's module) | Roua/Abd Rahman |
| T10 | Coupon reused/exhausted concurrently | Coupon lock, unique buyer-use row, cap constraint | Constraints present; redemption/concurrency Pending | Mhamad |
| T11 | Forged or substituted gateway response | HMAC all response bindings, service token, amount/currency verification | `shared/payments.py`, `tests/test_payments.py`; integration Pending | Nour |
| T12 | Duplicate request double charges or creates two orders | Persisted scoped idempotency, request hashes, unique charge/order | `services/checkout.py::_replay/_reserve`; `tests/test_checkout.py` (replay, 409, per-buyer scope, charge-ID reuse), `tests/test_checkout_postgres.py::test_concurrent_retries_with_one_key_create_one_order_and_one_charge`; gateway side Pending (Nour) | Abd Rahman/Nour |
| T13 | CSRF changes state through logged-in browser | Global CSRF incl login; same-site cookie | `tests/test_http.py`; each feature preserves control | Joud/all |
| T14 | Injection or script execution | Bound SQL, escaped Jinja, CSP, strict validation | Foundation catalog/header tests; feature checks Pending | All |
| T15 | Credential/coupon guessing | Login/preview/checkout rate limits | Wiring/tests present; completed feature scenarios Pending | Joud/Mhamad/Abd Rahman |
| T16 | Untraceable attack or sensitive log leak | Required event schemas, bounded machine values, safe errors, UTC/request correlation | `tests/test_audit.py`, checkout/HTTP policy log tests; helpers implemented, owner feature-event calls Pending | Zakaria/all |
| T17 | Default Admin bypass / Finance privilege mixing | Bootstrap restriction, constrained staff roles | Foundation policy/constraints; bootstrap endpoint Pending | Joud |
| T18 | Gateway result substituted, altered or replayed onto another order | HMAC verify (Nour) + coordinator re-checks amount/currency/key/request hash; unique charge ID | `services/checkout.py::verify_payment_binding`; `tests/test_checkout.py::test_unverifiable_gateway_result_never_creates_an_order`, `::test_coordinator_rechecks_payment_bindings`, `::test_a_charge_id_can_be_bound_to_only_one_order` | Abd Rahman/Nour |
| T19 | Discount abuse: rounding, oversize fixed coupon, negative total | Decimal ROUND_HALF_UP, cap at subtotal, integer cents only | `services/pricing.py`; `tests/test_checkout_money_and_input.py`, `tests/test_checkout.py::test_fixed_coupon_never_makes_total_negative` | Abd Rahman/Mhamad |
| T20 | Mixed-seller cart or decline that still moves stock/coupon | Single-seller check on locked rows; decline writes no stock/coupon | `tests/test_checkout.py::test_products_from_two_sellers_are_rejected`, `::test_declined_card_creates_failed_order_and_leaves_stock_and_coupon` | Abd Rahman |
| T21 | Partial checkout commit (helper commits early) breaks atomicity | One coordinator commit; `before_commit` hook refuses helper commits; rollback detection; exact-once stock/coupon verification | `services/checkout.py::_in_transaction/_decrement/_redeem`; `tests/test_checkout.py::test_helper_that_commits_is_detected_and_no_order_is_created` (no attempt row persists, key reusable), `::test_helper_that_swallows_the_refusal_still_aborts_checkout` | Abd Rahman |

Detailed STRIDE analysis, attack tree and live-attack commands for checkout, inventory
and the order workflow: [threat_model/checkout_member4.md](threat_model/checkout_member4.md).

## Required final evidence

For each threat: identify the entry point and attacker, describe the abuse scenario,
link the implemented control, link an actual automated test or reproducible demo,
and state residual limitations. Include exact commands and expected results for live
attacks. Review every class security topic, not just this initial register.
Payment crash reconciliation across two databases remains outside the simplified
transaction guarantee; explain it honestly rather than claiming distributed atomicity.

## Primary implementation references

- [Flask application factories](https://flask.palletsprojects.com/en/stable/patterns/appfactories/)
- [SQLAlchemy transaction management](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html)
- [Compose startup and health dependencies](https://docs.docker.com/compose/how-tos/startup-order/)
- [GitHub protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)
- [Python HMAC and constant-time digest comparison](https://docs.python.org/3/library/hmac.html)
- [HMAC construction in RFC 2104](https://www.rfc-editor.org/info/rfc2104/)
- [Flask-WTF global CSRF and AJAX tokens](https://flask-wtf.readthedocs.io/en/1.2.x/csrf/)
