# Threat decisions and evidence

This is the detailed register for the stable index in [SECURITY.md](../SECURITY.md).
`I` = implemented at the stated core layer, **not a deployment-wide guarantee**;
`P` = partial implementation or unproven real integration; `O` = open design/control
work. "High" and "Medium" are provisional triage (harm/exposure stated below), not
a likelihood-times-impact formula. Owners confirm final ratings/decisions using the
course method when Lecture 2 is available. No residual risk has been accepted here.

## Register overview

| ID | STRIDE | Where | Actor | Status / provisional priority and reason | Owner |
| --- | --- | --- | --- | --- | --- |
| T01 | I,E | F02,F03,F06; PROC1,D1 | TA02,TA03 | P / High: direct-ID or list access can expose another buyer's address | Zakaria/Roua/Nour |
| T02 | E,T | F03,F06; PROC1 | TA03 | P / Medium: unverified seller can gain publication capability | Zakaria/Roua |
| T03 | E,T | F02,F06; PROC1 | TA03 | P / Medium: dual-role account can manipulate its own sales | Zakaria/Abd Rahman |
| T04 | T,E | F02,F03,F06; PROC1,D1 | TA02,TA03 | P / High: skipped states can authorize false fulfilment | Zakaria/Roua/Nour |
| T05 | E,T | F01-F05; PROC1 | TA01-TA05 | I core / High: missing/failed policy could expose all feature families | Zakaria/all route owners |
| T06 | S,E | F01-F06; PROC1 | TA01-TA03 | P / High: trusting submitted roles/owners creates privilege escalation | Zakaria/Joud |
| T07 | S,E | F01-F04,F06; PROC1,D1 | TA01,TA05 | P / High: stolen or suspended sessions retain valuable permissions | Joud/Zakaria |
| T08 | T | F02,F06; PROC1,D1 | TA02 | P / High: easy JSON edits can underpay or corrupt quantities | Abd Rahman |
| T09 | T,D | F02,F03,F06; D1 | TA02,TA03 | P / High: valid concurrent checkouts can both buy the final unit | Roua/Abd Rahman |
| T10 | T | F02,F05,F06; D1 | TA02,TA04 | P / High: parallel/repeated use can exceed discount budget | Mhamad/Abd Rahman |
| T11 | S,T,E | F07,F08; PROC2 | TA06 | P / High: counterfeit approval can create unpaid goods | Nour |
| T12 | T,R | F02,F06-F09; D1,D2 | TA02,TA06 | P / High: duplicate charge/order from ordinary retries or scripts | Abd Rahman/Nour |
| T13 | T,E | F01-F05; PROC1 | TA01 | I baseline / High: cross-site browser actions can spend/change another account's state | Joud/all |
| T14 | T,I | F01-F06,F08; PROC1,D1 | TA01-TA03 | P / High: new unescaped/query/error paths can expose data or run script | All feature owners |
| T15 | S,D | F01,F02,F05 | TA01,TA02 | P / Medium: password/coupon guessing remains possible across many IPs | Joud/Mhamad/Abd Rahman |
| T16 | R,T,I | F04,F05,F08,F10,F11; D3 | TA02,TA04,TA07,TA08 | P / High: absent/false/deleted evidence hides financial or staff abuse | Zakaria/all producers |
| T17 | S,E | F01,F04,F05,F12; PROC1,D1 | TA01,TA04 | P / High: default Admin or mixed staff roles bypass separation | Joud/Zakaria |
| T18 | S,T,E | F06-F09; PROC1,PROC2,D1 | TA02,TA06 | P / High: a genuine result can be substituted onto another checkout | Abd Rahman/Nour |
| T19 | T | F02,F05,F06; PROC1 | TA02,TA04 | P / Medium: rounding/fixed-discount mistakes alter totals | Abd Rahman/Mhamad |
| T20 | T | F02,F06; PROC1,D1 | TA02 | P / High: mixed sellers or decline side effects break payment/stock integrity | Abd Rahman/Roua/Mhamad |
| T21 | T | F06; PROC1,D1 | TA07 or faulty trusted helper | P / High: early helper commit leaves partially applied checkout | Abd Rahman + adapter owners |
| T22 | E,I,T | F06,F09,F12,F13; D1,D2 | TA07,TA08 | O / High: runtime DB superuser broadens a service compromise | Zakaria/Nour/Abd Rahman |
| T23 | S,I,T | F01-F05,F07,F08,F12,F13 | TA05-TA08 | O deployment / High: plaintext or leaked secrets permit impersonation | Zakaria/Joud/Nour |
| T24 | T,E | F12,F13 lifecycle | TA07,TA08 | P / High: compromised trusted artifact can execute with app privileges | Zakaria/all |
| T25 | I | F01-F06,F08-F11; D1-D3 | TA02-TA04,TA07,TA08 | O policy / Medium: unnecessary disclosure/retention links personal purchases | All owners / Zakaria |
| T26 | D | F01-F13; PROC1,PROC2,D1-D3 | TA01,TA02,TA06 | P / Medium: floods/locks/log/storage growth can deny legitimate service | Zakaria/Abd Rahman/Mhamad/Nour |
| T27 | T (business abuse) | F01,F02,F05,F06 | TA02 | O decision / Medium: one person can farm discounts across accounts | Mhamad/Joud |

Actor/flow ranges refer to the explicit numbered inventories, not new anonymous
components. Types can overlap; root-cause duplicates T11/T18 and T08/T19 stay
separate only to preserve the existing team's IDs and distinguish forgery/binding
and input/math coverage.

## Detailed records

### T01 Other-owner data and operations

Attacker changes an order/product ID or enumerates a list to read a victim's address
or act on a competitor's order. Mitigate with P1 and owner-filtered SQL.
Evidence: [policy](../../marketplace/policy.py), [DB-backed gate tests](../../tests/test_authorization_routes.py)
(`test_buyer_order_detail_uses_database_owner`, `test_seller_order_detail_uses_database_owner`).
Residual: test-only 204 handlers prove the guard, not final list serialization. Owners
must test real list/detail/write handlers without test sentinels. Decision: mitigate.

### T02 Unverified publication

A Seller submits verification flags or calls publish directly to expose a listing.
P2 and draft-only creation are the controls. `test_publish_ignores_forged_verification_and_owner`
and `test_database_verification_changes_apply_to_existing_session` in the gate tests
cover trusted DB attributes. Roua still implements creation/update/publish and must
prove no alternate write path accepts status. Decision: mitigate; no button-only control.

### T03 Self-dealing

A Buyer+Seller buys its own product while relying on its Buyer permission. Role
union must not disable P3. Evidence: [role matrix](../../tests/test_authorization_matrix.py),
`test_draft_and_self_purchase_are_denied_by_policy` and
`test_policy_is_rechecked_on_locked_rows` in [checkout tests](../../tests/test_checkout.py).
Residual: final real inventory adapter/recheck integration remains. Decision: mitigate.

### T04 Invalid order-state actions

A legitimate owner directly calls ship/deliver repeatedly or out of sequence. P1/P4
gate tests cover every Paid/Failed/Shipped/Delivered state; the [PostgreSQL recheck](../../tests/test_authorization_postgres.py)
shows a refreshed locked order denies a stale permission. Real ship/deliver handlers
must lock and enforce the state transition and tracking requirement. Decision: mitigate;
current gate evidence does not prove actual state mutation.

### T05 Missing or failing policy

A newly added route omits protection, uses the wrong action, or grants on evaluator
failure. The global guard denies unknown/unprotected routes; policy errors/non-boolean
results deny and audit. Evidence: [policy tests](../../tests/test_policy.py), matrix,
`test_each_policy_failure_denies_real_route_and_logs_only_safe_reason`, and
`test_malformed_route_action_denies_and_logs_without_rejected_value` in gate tests.
Residual: a syntactically valid but semantically wrong route/action mapping still
needs endpoint-contract review. Decision: mitigate, preserve regression checks.

### T06 Forged attributes

The client claims a privileged role, another owner or Verified status in a body,
query or cookie. Attributes come from DB/current session identity. Gate tests
`test_session_claims_cannot_override_database_roles`,
`test_tampered_session_cookie_is_not_authenticated` and role/verification refresh
tests exist. Registration allowlists/account mutation handlers await Joud. Decision: mitigate.

### T07 Old or stolen sessions

An attacker keeps a suspended/password-revoked cookie or uses stolen credentials.
DB suspension/session-version checks exist in [auth](../../marketplace/auth.py);
`test_suspension_invalidates_existing_session_and_blocks_login` and
`test_password_version_revokes_session` in [HTTP tests](../../tests/test_http.py) cover the foundation.
Checkout also tests a suspended buyer after the gate. Actual Admin/password endpoints
must increment versions and prove old sessions remain invalid after reactivation.
Credential theft is not solved by session version alone. Decision: mitigate.

### T08 Client-controlled price or invalid quantity

Buyer adds totals/status/identity or submits zero, negative, boolean/fractional or
oversized quantities to underpay/corrupt an order. [Input parser](../../marketplace/services/checkout_input.py)
and [pricing](../../marketplace/services/pricing.py) enforce server values/bounds.
`test_client_money_status_and_identity_fields_are_rejected` and quantity/field tests
exist. Decision: mitigate; rerun with real adapters and full Buyer UI before closure.

### T09 Overselling

Two valid requests race for the last unit, or seller stock updates do not cooperate
with checkout locks. Coordinator sorts/locks fresh products and checks exact
decrement/stock bounds. [PostgreSQL checkout test](../../tests/test_checkout_postgres.py)
`test_two_buyers_racing_for_the_last_unit_produce_one_paid_order` uses contract fakes.
Roua's real inventory/edit paths must use compatible transactions/locks and rerun it.
Decision: mitigate; a CHECK constraint alone does not prevent two paid orders.

### T10 Coupon expiry, reuse and cap races

Buyer guesses, reuses or concurrently redeems an ineligible coupon; a malformed
Finance definition can also undermine eligibility. Planned real coupon quote/redeem
must check UTC dates, once-per-Buyer, global cap and lock within coordinator's session.
Unique usage constraints and fake-backed [checkout/PG tests](../../tests/test_checkout_postgres.py)
exist, including `test_two_buyers_racing_for_the_last_coupon_use_redeem_it_once` and
`test_one_buyer_two_keys_cannot_use_a_coupon_twice_concurrently`. Mhamad must add
definition/boundary/real-adapter tests. Decision: mitigate; preview never reserves use.

### T11 Counterfeit gateway approval

Peer/attacker sends an unauthenticated charge or forged Approved response. Token
check exists in [gateway](../../gateway/__init__.py); canonical HMAC and constant-time
verification exist in [shared/payments.py](../../shared/payments.py) with
[tampering tests](../../tests/test_payments.py). Nour must implement the charge handler
and client that actually calls the verifier. A well-shaped dict is not cryptographic
evidence. Decision: mitigate; use T18 for genuine-result misbinding and T23 for transit secrecy.

### T12 Retry duplication

Buyer double-clicks, sends parallel retries, or reuses a key with another payload.
Coordinator scopes key by Buyer, persists request fingerprint, serializes attempts,
replays Paid/Failed and enforces unique charge/order binding. Evidence includes
`test_same_key_and_payload_replays_without_second_charge` and
`test_concurrent_retries_with_one_key_create_one_order_and_one_charge`.
Nour must provide real persistent key/hash replay behavior in D2 and concurrent charge
tests; the current fake is not a real gateway. Decision: mitigate; keep the cross-DB crash limit explicit.

### T13 Cross-site requests

Another site submits a state change using a victim's browser cookie. Global CSRF
and SameSite/HTTP-only cookie settings are present; login token rotation and
`test_checkout_requires_csrf_login_and_buyer_role` cover existing flows. All future
browser/API mutations preserve CSRF, including staff APIs. Gateway service token
auth is a separate non-browser mechanism. Decision: mitigate; no blanket exemptions.

### T14 Injection, stored script or unsafe error output

Untrusted product/text/query data becomes SQL/script or an exception leaks internals.
Bound SQL, escaped catalog Jinja, CSP and safe envelopes exist; HTTP tests cover
catalog escaping. Every owner's new templates, response fields and queries require
negative tests. Code baseline is not a guarantee for future endpoints. Decision: mitigate.

### T15 Credential and coupon guessing

Bot guesses passwords/coupon codes or distributes attempts across IPs. Existing
login/preview/checkout endpoint rates are tested in HTTP tests. Actual coupon
validation and registration/credential lifecycle still need owners' tests. Memory
limits apply to one process; many IPs and scaled workers remain concerns. Decision: mitigate;
record residual instead of claiming IP limits eliminate guessing.

### T16 Missing, forged, deleted or leaking audit evidence

Fraud or staff actions go unrecorded; compromised producer fabricates/omits events;
operator deletes logs; raw payloads disclose PII/secrets. [Audit helpers](../../marketplace/audit.py)
and [audit tests](../../tests/test_audit.py) enforce schemas/IDs/codes, not immutable storage.
Checkout emits committed payment/state and safe rejection events; other owners must
add their events. Operator access/retention/tamper evidence/volume behavior remain
open. Decision: mitigate; no claim of cryptographic non-repudiation from stdout.

### T17 Default Admin or separation bypass

Attacker uses documented demo defaults, bypasses bootstrap, combines staff/customer
roles, or tries Admin Finance operations. Reset/role gates and DB constraints exist;
`test_admin_reset_and_separation_of_duties` covers current rules. Joud must implement
bootstrap/verification/suspension and their event/session tests. A legitimate Admin
misusing permitted verification is not prevented by RBAC alone; preserve attribution
and review residual business trust. Decision: mitigate; no new MFA/KYC workflow is silently required.

### T18 Payment-result substitution

Attacker replays a genuine approval for another amount/key/order. Nour's verifier
must bind signature, protocol, request hash, amount, currency and key; coordinator
independently rechecks these fields and unique charge ID. Evidence:
`test_coordinator_rechecks_payment_bindings`,
`test_unverifiable_gateway_result_never_creates_an_order`, and
`test_a_charge_id_can_be_bound_to_only_one_order` in checkout tests. Decision: mitigate;
real verifier/client integration still pending, and signatures do not provide encryption.

### T19 Discount arithmetic abuse

Buyer chooses rounding edge values or a fixed coupon exceeding subtotal to obtain
an incorrect/negative total. Integer cents, Decimal ROUND_HALF_UP and capping are
implemented; [money/input tests](../../tests/test_checkout_money_and_input.py) include
`test_percentage_discount_rounds_half_up_to_the_cent` and fixed/range tests.
Decision: mitigate; Mhamad's real eligibility/value adapter must use the same rules,
not duplicate float arithmetic. This differs from T10's redemption race.

### T20 Mixed sellers or decline side effects

Buyer mixes sellers, or a decline still decrements stock/consumes a coupon.
Coordinator tests `test_products_from_two_sellers_are_rejected` and
`test_declined_card_creates_failed_order_and_leaves_stock_and_coupon` cover the
contract-fake flow. Real adapters must operate in the same transaction and preserve
these properties; replay of Failed must not charge again. Decision: mitigate.

### T21 Partial transaction by a helper

A helper commits/rolls back early or does not apply exactly one stock/redemption
effect. Coordinator detects SQLAlchemy early commits/rollbacks and verifies effects;
tests include `test_helper_that_commits_is_detected_and_no_order_is_created` and
`test_helper_that_swallows_the_refusal_still_aborts_checkout`. Decision: mitigate;
trusted same-process code is not sandboxed, and a gateway charge plus D1 commit
cannot be made atomic by these guards. Owner adapter integration remains.

### T22 Excessive database privilege

A compromised service connects using its configured PostgreSQL initialization
superuser and reads/drops its cluster's tables. Separate D1/D2 clusters/credentials
limit cross-service reach but not own-cluster damage. Evidence: [Compose](../../compose.yaml)
sets `POSTGRES_USER` and passes that identity to runtime; no lower-privilege role is
verified. Decision: mitigate (open). Zakaria/Nour coordinate proposed migration/runtime
role separation with Abd Rahman; do not change DB initialization or grants in this documentation PR.

### T23 Secret exposure and plaintext transport

Network observer reads bearer/session data on HTTP, or operator/repository exposure
reveals signing/session/DB keys. Generated ignored secrets and no public gateway/DB
host ports are partial controls. Current HTTP is explicitly unencrypted. Decision:
mitigate for deployment: reviewed HTTPS/certificate checks, restricted secret files,
rotation and non-demo credentials. No TLS deployment, key rotation test or public
hardening is claimed. A compromised HMAC-key holder can forge results; key secrecy matters.

### T24 Trusted artifact compromise

Compromised dependency/image/workflow/operator delivers malicious code. Python
dependency versions are pinned and CI action SHAs immutable, but [Dockerfile](../../Dockerfile)
uses mutable image tags; pip pins alone are not verified artifact provenance.
Decision: mitigate; inventory/review/update sources and scan artifacts as a bounded
release task. Detailed supply-chain modeling may expand with Lecture 2. No app/code
changes or dependency updates are made by this model.

### T25 Privacy lifecycle and excessive disclosure

Buyer/staff/operator accesses more contact/address/history or linkable log data than
needed, or retained data outlives its purpose. P1, response shape and safe logs are
partial controls. No retention/disposal/access policy or privacy compliance proof
is currently provided. Decision: mitigate through the [LINDDUN review](STRIDE_PRIVACY.md),
explicit field/access/lifecycle decisions and synthetic demo data. Do not assert a
particular law or silently add unrequested account-deletion APIs.

### T26 Resource exhaustion

Bots or valid accounts exhaust request, database, lock, audit disk or idempotency
storage capacity. Rate/body/list bounds help; locks span the gateway call and key/log
records can grow. Decision: mitigate within demo capacity and document residuals:
bounded log retention/access, capacity observation and rate-limit deployment assumptions
remain owner tasks. A02 excludes network-timeout engineering, not ordinary request
abuse. Do not run destructive load tests against shared/demo or public environments.

### T27 Multiple-account discount farming

One person registers multiple real Buyer accounts and claims each account's allowed
coupon use. Once-per-Buyer plus global cap is the assigned rule; it does not establish
one human per account. Decision: **proposed residual acceptance for coursework, pending
team confirmation**, not approved here. Alternatively scope a separate identity/product
change deliberately. No phone verification, real identity checking or per-person
constraint is silently added. Mhamad/Joud record the decision and why before final submission.

## Evidence commands and closure

Use the existing dependencies and **dedicated test databases**, never live customer
data. The named functions above are in the linked files; parameterized cases are
run by the file commands. Test names are references, not claims every command ran
on a real gateway.

```sh
python -m pytest tests/test_authorization_matrix.py tests/test_authorization_routes.py tests/test_audit.py -q
python -m pytest tests/test_checkout.py tests/test_checkout_money_and_input.py tests/test_payments.py -q
python -m pytest -m postgres -q
```

The last command needs migrated TEST_DATABASE_URL/TEST_GATEWAY_DATABASE_URL; absent
URLs cause skips. CI provides isolated PostgreSQL jobs. Track full integration
evidence separately from unit (`U`), authorization gate (`G`) and contract fake (`F`)
evidence. A PostgreSQL race with fake adapters is still `F+PG`, not real end-to-end.
Owners close an item only after the relevant implementation, negative tests and
real integration evidence exist, with remaining assumptions/residual risk explicit.
