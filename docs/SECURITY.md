# Marketplace threat model and implementation traceability

Version 1, November 17, 2026. Modeled against `main` at `e4d036a`, including
Abd Rahman's merged checkout work. This is a living security model, not a statement
that unfinished integrations are secure. Only documentation changes accompany it.

## Reading order and method

| Part | Content |
| --- | --- |
| This document | Scope, diagrams, assets, actors, assumptions and the stable threat index |
| [System flows](threat_model/SYSTEM_MODEL.md) | Numbered elements, flows/protocols and trust boundaries |
| [STRIDE and privacy](threat_model/STRIDE_PRIVACY.md) | Six questions on every flow, store/process checks and LINDDUN review |
| [Threat records](threat_model/THREATS.md) | Attack scenarios, provisional priority, controls, evidence and residual gaps |
| [Attack trees and abuse cases](threat_model/ATTACK_TREES.md) | Four attacker goals, explicit AND/OR paths, acceptance criteria |
| [Team actions](threat_model/TEAM_ACTIONS.md) | What each owner must verify, implement, test and update |
| [Review and validation](threat_model/REVIEW.md) | Independent review, corrections, checks and evidence limits |
| [Checkout contribution](threat_model/checkout_member4.md) | Abd Rahman's unchanged feature analysis and attack commands |

Method source: AUB **Threat Modeling Lecture 1: Modeling the system and finding
threats**, supplied class PDF, 61 PDF pages. PDF pages 11-22 cover DFDs, boundaries,
assets/actors/assumptions; 24-39 cover STRIDE; 40-54 cover attack trees/abuse cases;
55-60 cover privacy and the register. PDF page numbers differ from printed slide
numbers. Lecture 2 was not supplied: the High/Medium priorities here are working
triage estimates with reasons, not an asserted course rating formula or accepted
residual-risk decision. No open risk is silently marked accepted.

The lecture's Forkful application is an example, not our architecture. We do not add
webhooks, a real PSP, refunds, GPS, WebSockets, real card collection, or a Pending
order state. Our gateway is **team-owned code and a separate service**, not a vendor
that inherits payment security or accepts transferred fraud risk.

## Scope and current implementation

In scope: Visitor, Buyer, Buyer+Seller, Admin and Finance flows; custom policy,
checkout and coupon logic; simulated charges; inventory/coupon/order integrity;
authentication, logs, personal data and local deployment credentials. Buyer/Seller
features need web pages; Admin/Finance use authenticated APIs. Out of scope by the
brief: gateway timeouts/network failures, real banking/card fraud and real payment
provider operation. Distributed crash recovery is an explicitly unresolved limit,
not something solved by a marketplace SQL transaction.

Current evidence: policy/audit/login/catalog foundations are present. Checkout
validation, pricing, idempotency and transaction coordination are implemented and
tested with **contract fakes**. Real inventory/coupon/gateway adapters and most Seller/order handlers remain
pending. Account/Admin handlers and Buyer checkout UI are implemented on this
branch; their latest security evidence is in ACCOUNT_SECURITY_REVIEW.md. See [STATUS.md](STATUS.md).
The HTTP checkout endpoint reports `integration-pending` and returns 501 until its
required adapters exist; a fake-backed test is not a successful real gateway flow.

Local protocols are HTTP and PostgreSQL SQL over the Compose network; only
marketplace port 5000 is bound to host loopback. The gateway/databases have no
published host ports. Isolation does not encrypt traffic. HTTPS/certificate
verification for deployed links remains an owner obligation under T23.

## Context diagram

![Context diagram](threat_model/diagrams/context.svg)

[Editable Mermaid source](threat_model/diagrams/context.mmd). E1-E6 are actors/clients;
the entire platform is one context process. The detailed view identifies its two
running application processes, their stores and internal trust boundary.

## Level 1 data flow diagram

![Level 1 DFD](threat_model/diagrams/level1.svg)

[Editable Mermaid source](threat_model/diagrams/level1.mmd). Solid data arrows show
present interfaces; dashed F07-F09/F11 indicate incomplete real integrations.
A solid actor interface can still have stub business handlers: see the flow table
and implementation status, not the line style, for feature completion. TB2 is a
logical role/ownership boundary enforced inside PROC1, not a third service. PROC
names deliberately avoid colliding with authorization policies P1-P4.

## Checkout zoom

![Checkout sequence](threat_model/diagrams/checkout.svg)

[Editable Mermaid source](threat_model/diagrams/checkout.mmd). This is the contracted
new-request path and the coordinator's fake-backed tested path. Identical retries
return the persisted order before charging; a changed payload under the same key is
rejected. The real gateway/inventory/
coupon calls are pending. SQL changes commit in D1 only after a verified response;
D2 cannot participate in that SQL transaction. Replays return the prior result
without intentionally creating a new charge.

## Assets

| ID | Asset and sensitivity | Where / harm |
| --- | --- | --- |
| AS01 | Names, emails, phones, shipping addresses; personal | D1/F01-F06; account takeover, privacy loss, disclosure to another seller/buyer |
| AS02 | Session/configuration, gateway/signing and DB secrets; secret | Browser cookie/server environment/F07-F08/F12-F13; impersonation or database access |
| AS03 | Prices, totals, discounts and payment authenticity; financial integrity | D1/D2/F02/F07-F09; unpaid goods, wrong charges, false Paid status |
| AS04 | Stock, coupon counters and unique redemption records; business integrity | D1/F06; overselling or unauthorized discount budget use |
| AS05 | Role, verification, owner and order state; privileged capability | PROC1/D1; actions outside role/ownership/workflow |
| AS06 | Audit events and their attribution; confidential/pseudonymous evidence | D3/F10-F11; concealed fraud or linkage of personal activity |
| AS07 | Service, DB, lock and log capacity; availability | PROC1/PROC2/D1-D3; legitimate users cannot check out |
| AS08 | Published catalog; public but integrity-sensitive | F01/D1; fraudulent product data or accidental Draft exposure |

## Threat actors

| ID | Actor / motive | Capability assumed |
| --- | --- | --- |
| TA01 | Anonymous bot or account-takeover attacker | Arbitrary HTTP bodies, IDs, cookies, request bursts; no initial trusted session |
| TA02 | Dishonest Buyer | Valid session/CSRF token; edits requests, retries, parallel calls, multiple accounts |
| TA03 | Dishonest Seller / Buyer+Seller | Own listings and normal Buyer rights; tries competitors' resources or self-purchase |
| TA04 | Dishonest/compromised Admin or Finance account | Legitimate limited staff permissions; Admin is not a superuser with Finance rights |
| TA05 | Suspended user / stolen-session holder | Retains an old cookie; cannot assume old roles or validity remain authoritative |
| TA06 | Network observer / compromised local peer | Sees/replays/modifies reachable plaintext traffic; no signing secret assumed initially |
| TA07 | Compromised application or dependency | Process secrets/DB identity; may bypass normal in-process code, so least privilege limits harm |
| TA08 | Careless/malicious operator or repository account | Configuration, artifacts, seeds or log access; host control is stronger than an application role |

Users with legitimate access are explicitly included. A fully compromised process
is not constrained by the same policy functions it can rewrite; helpers do not
sandbox malicious Python. T22-T24/T16 address the resulting exposure and limits.

## Assumptions and how to check them

| ID | Assumption / boundary | Owner | Check and current result |
| --- | --- | --- | --- |
| A01 | Only exact test labels, no real card numbers or banking | Nour / Abd Rahman | OpenAPI and `shared/payments.py` input enum; utility tests present, real charge handler pending |
| A02 | Gateway always responds; timeout/network-failure handling is outside brief | Nour | Explicit coursework assumption, not a measured production availability guarantee; no real-provider fallback inferred |
| A03 | Local Compose is development, not a public HTTPS deployment | Zakaria / all | `compose.yaml` publishes only loopback marketplace; HTTP and Secure=false are visible; deployed TLS unresolved T23 |
| A04 | Services keep distinct DB credentials and never read the other's DB | Zakaria / Nour | Separate URLs/clusters and metadata; schema tests exist; runtime DB users are still privileged PostgreSQL initialization users (T22) |
| A05 | Nour's adapter returns payment fields only after HMAC verification | Nour | Utility verifies all bindings; coordinator rechecks bindings; actual `gateway_client` absent, so integration remains unproven |
| A06 | Same-process helper modules are trusted reviewed project code | All owners | Coordinator detects early SQLAlchemy commit/rollback and checks effects; this is bug defense, not isolation from arbitrary compromised Python |
| A07 | Secrets stay server-side and demo defaults are not public deployment credentials | Zakaria / Joud / Nour | Generated ignored .env and separate keys; no secret values in model; seed defaults/rotation/access need final deployment check T23/T17 |
| A08 | Stdout logs are evidence but not inherently immutable | Zakaria / operator | Application cannot claim tamper-proof evidence from JSON schemas; sink access/retention/availability need decisions under T16/T26 |
| A09 | Coupon once-per-Buyer does not prove once-per-human | Mhamad / Joud | Registration identity assurance is limited; multiple accounts are a residual business question T27, not an invented extra assignment rule |
| A10 | Current source snapshot and fake-backed tests match owners' intended interfaces | Each owner | Re-read real merged adapters and re-run integration/concurrency evidence after each relevant PR; no automatic current-to-future guarantee |

## Stable threat index

The index below preserves T01-T21, including the checkout owner's additions.
[Detailed records](threat_model/THREATS.md) carry the flow references, actors,
working priorities, decisions and honest aggregate status. An implemented component
or passing gate does not close a threat whose real feature integration is pending.

### Threat register

| ID | Threat and affected feature | Control | Implementation/evidence | Owner |
| --- | --- | --- | --- | --- |
| T01 | Buyer changes order/product ID to access another owner's data | Central P1 + owner-filtered lists | `tests/test_authorization_routes.py`: buyer/seller order gates load real DB owners; final list filtering/feature handlers Pending | Zakaria + route owners |
| T02 | Unverified Seller publishes via direct request | P2; draft-only create, separate publish action | `tests/test_authorization_routes.py`: forged verification denied, DB verification changes apply to current session; real publish handler Pending | Zakaria/Roua |
| T03 | Buyer+Seller purchases own listing | Role union plus P3; locked recheck | `tests/test_authorization_matrix.py`, `tests/test_authorization_routes.py`; checkout: `services/checkout.py::_locked_checkout` re-runs `authorize` on locked rows, `tests/test_checkout.py::test_draft_and_self_purchase_are_denied_by_policy`, `::test_policy_is_rechecked_on_locked_rows` | Zakaria/Abd Rahman |
| T04 | User skips/repeats order state | P1/P4 and conditional locked update | Route gates test all four states/wrong owners; `tests/test_authorization_postgres.py` tests refreshed locked state; real shipping/delivery writes Pending | Zakaria/Roua/Nour |
| T05 | New route or policy error bypasses permissions | Global guard, missing grants deny, errors fail closed | `tests/test_http.py`, `tests/test_authorization_matrix.py`, `tests/test_authorization_routes.py`: every policy error denies/logs; full role/action/config checks | Zakaria |
| T06 | Role or verification spoofed in browser | Server-loaded attributes, registration allowlist | Route tests reject body/query/session role claims and tampered cookies, observe DB role changes; registration and tampering tests in `tests/test_accounts.py` and `tests/test_account_hardening.py`; real Seller/order serialization still owner-dependent | Zakaria/Joud |
| T07 | Suspended/stolen old session remains usable | DB suspension + version check each request | Account/Admin suspension, password/bootstrap/logout revocation and absolute session-age tests in `tests/test_accounts.py` and `tests/test_account_hardening.py`; dedicated PostgreSQL logout test included | Joud |
| T08 | Forged prices/negative/fractional quantities | Exact request schemas, strict integers, server calculations | `services/checkout_input.py`, `services/pricing.py`; `tests/test_checkout.py` (client money/status fields, quantities), `tests/test_checkout_money_and_input.py` | Abd Rahman |
| T09 | Concurrent overselling | Product locks, ordered lock acquisition, bounded updates | Coordinator: sorted IDs, expired identity map, exact-once decrement check; `tests/test_checkout_postgres.py::test_two_buyers_racing_for_the_last_unit_produce_one_paid_order` (contract fakes; re-run with Roua's module) | Roua/Abd Rahman |
| T10 | Coupon reused/exhausted concurrently | Coupon lock, unique buyer-use row, cap constraint | Constraints present; redemption/concurrency Pending | Mhamad |
| T11 | Forged or substituted gateway response | HMAC all response bindings, service token, amount/currency verification | `shared/payments.py`, `tests/test_payments.py`; integration Pending | Nour |
| T12 | Duplicate request double charges or creates two orders | Persisted scoped idempotency, request hashes, unique charge/order | `services/checkout.py::_replay/_reserve`; `tests/test_checkout.py` (replay, 409, per-buyer scope, charge-ID reuse), `tests/test_checkout_postgres.py::test_concurrent_retries_with_one_key_create_one_order_and_one_charge`; gateway side Pending (Nour) | Abd Rahman/Nour |
| T13 | CSRF changes state through logged-in browser | Global CSRF incl login; same-site cookie | `tests/test_http.py`; each feature preserves control | Joud/all |
| T14 | Injection or script execution | Bound SQL, escaped Jinja, CSP, strict validation | Foundation catalog/header tests; feature checks Pending | All |
| T15 | Credential/coupon guessing | Login/preview/checkout rate limits | IP limits plus shared login-email/per-Buyer limits; cross-IP and cross-login-route tests in `tests/test_account_hardening.py`; real coupon/checkout scenarios still integration-dependent | Joud/Mhamad/Abd Rahman |
| T16 | Untraceable attack or sensitive log leak | Required event schemas, bounded machine values, safe errors, UTC/request correlation | `tests/test_audit.py`, checkout/HTTP policy log tests; helpers implemented, owner feature-event calls Pending | Zakaria/all |
| T17 | Default Admin bypass / Finance privilege mixing | Bootstrap restriction, constrained staff roles | Bootstrap/default replacement and self-suspension safeguard tested in `tests/test_accounts.py` / `tests/test_account_hardening.py` | Joud |
| T18 | Gateway result substituted, altered or replayed onto another order | HMAC verify (Nour) + coordinator re-checks amount/currency/key/request hash; unique charge ID | `services/checkout.py::verify_payment_binding`; `tests/test_checkout.py::test_unverifiable_gateway_result_never_creates_an_order`, `::test_coordinator_rechecks_payment_bindings`, `::test_a_charge_id_can_be_bound_to_only_one_order` | Abd Rahman/Nour |
| T19 | Discount abuse: rounding, oversize fixed coupon, negative total | Decimal ROUND_HALF_UP, cap at subtotal, integer cents only | `services/pricing.py`; `tests/test_checkout_money_and_input.py`, `tests/test_checkout.py::test_fixed_coupon_never_makes_total_negative` | Abd Rahman/Mhamad |
| T20 | Mixed-seller cart or decline that still moves stock/coupon | Single-seller check on locked rows; decline writes no stock/coupon | `tests/test_checkout.py::test_products_from_two_sellers_are_rejected`, `::test_declined_card_creates_failed_order_and_leaves_stock_and_coupon` | Abd Rahman |
| T21 | Partial checkout commit (helper commits early) breaks atomicity | One coordinator commit; `before_commit` hook refuses helper commits; rollback detection; exact-once stock/coupon verification | `services/checkout.py::_in_transaction/_decrement/_redeem`; `tests/test_checkout.py::test_helper_that_commits_is_detected_and_no_order_is_created` (no attempt row persists, key reusable), `::test_helper_that_swallows_the_refusal_still_aborts_checkout` | Abd Rahman |
| T22 | Compromised service uses excessive database privilege | Separate clusters/credentials exist; least-privilege runtime DB roles remain open | `compose.yaml` PostgreSQL initialization users; no separate runtime grants verified | Zakaria/Nour; coordinate migrations with Abd Rahman |
| T23 | Plaintext link or exposed configuration leaks credentials/signing authority | Private local networking and ignored generated secrets are partial controls; deployed TLS, secret access/rotation and demo-default review remain open | HTTP is current local transport; do not claim encryption or public deployment readiness | Zakaria/Joud/Nour |
| T24 | Compromised dependency, image or workflow changes trusted code | Pinned Python dependencies and immutable CI action SHAs exist; image tags, hash/review/update evidence need review | `requirements.txt`, `Dockerfile`, `.github/workflows/ci.yml`; no runtime hardening change in this model | Zakaria/all |
| T25 | Personal data or linkable audit records are retained/exposed beyond need | Owner checks and safe logs exist; access minimization, retention and disposal decisions remain open | `models.py`, `audit.py`; privacy review in STRIDE_PRIVACY.md, no asserted legal compliance | All feature owners / Zakaria |
| T26 | Request/log/lock or storage growth exhausts service capacity | Endpoint limits, bounded bodies/lists exist; distributed floods, log retention and capacity monitoring remain open | `__init__.py`, `auth.py`, `checkout_routes.py`, `audit.py`, `compose.yaml`; single-process limits only | Zakaria/Abd Rahman/Mhamad/Nour |
| T27 | One person uses multiple legitimate Buyer accounts to farm coupons | Per-Buyer/global caps address assigned rules; per-person identity assurance is not required or implemented | Product-risk decision proposed for team review; never claim accepted or add identity features silently | Mhamad/Joud with Zakaria coordinating |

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

## Account and Buyer UI implementation evidence

Joud's account/Admin APIs and Buyer checkout controller are implemented on the
feature branch. See [JOUD_VALIDATION.md](JOUD_VALIDATION.md) for F01/F04/F12 and
T06/T07/T13/T15/T17/T23/T25 controls, negative tests, and evidence limits. This
does not establish real payment integration or close the shared deployment risks.

## Word-model account hardening addendum

[ACCOUNT_SECURITY_REVIEW.md](ACCOUNT_SECURITY_REVIEW.md) maps the original Word
T06/T07/T13/T15/T17/T23/T25/T28/T29/T34 to actual controls, regression tests and
remaining owner work. It supersedes historical account-stub status, while leaving
real gateway/coupon/inventory, deployment and residual decisions explicitly open.
