# Account security review against the Word threat model

> Historical feature report: current threat IDs and evidence are in [ACCEPTANCE.md](ACCEPTANCE.md) against the agreed [v2 PDF](threat_model/Marketplace_Threat_Model_v2.pdf). SMS support now includes migration 0003; statements below about no schema changes describe the earlier implementation.

Current merged evidence: [Joud final account/session and checkout index](ACCEPTANCE.md#joud-final-accountsession-and-checkout-evidence-november-29-2026).
This November 19 report is historical; later merged PRs supersede its checkout
key-release behavior and integration-pending notes. Its local results apply only
to the implementation reviewed then.

Reviewed November 19, 2026. Scope: Joud's account/Admin/session and Buyer checkout UI
work, plus the shared throttling decorators used by checkout and coupon preview.
The Word source is `../EECE503M_Marketplace_Threat_Model.docx`, assessment baseline
`616b0a77bb6197252bf9c587f144a9232093aba6`. Its recorded account stubs are historical;
this addendum maps the current implementation without rewriting teammates' work.
The supplied `Marketplace_Threat_Model.pdf` was a supplementary review checklist,
not an instruction to accept its risks or replace project contracts.

## Implemented controls and evidence

Threat IDs below retain the Word/repository meanings; the newer PDF uses different IDs.

| Word threat | Current control | Evidence |
| --- | --- | --- |
| T06/T17/T29 privilege and lifecycle confusion | Registration accepts only Buyer fields. Seller application retains Buyer and begins Unverified. Credential actions derive the actor from the authenticated identity; missing current password and injected target/role/reset fields are rejected. Both Admin defaults must change. | `accounts.py`; `test_accounts.py`; `test_password_tampering_cannot_select_a_target_or_privileged_branch` |
| T07/T29 stolen or stale sessions | Logout locks/reloads the actor, rechecks central authorization/session state, increments the database version and commits before clearing the browser cookie. This intentionally revokes ALL sessions for that account, including copied cookies. Password changes, bootstrap and suspension also revoke prior versions. | `auth.py`; `test_logout_revokes_copied_cookie_and_other_logins_but_not_other_accounts`; existing account revocation tests |
| T07 session lifetime | Signed `authenticated_at` has an eight-hour absolute maximum; reads, CSRF refresh and cookie refresh cannot extend it. Missing, malformed, future and expired ages deny. Credential-verified login/password change/bootstrap start a new lifetime. The cookie-signature lifetime is also bounded. | `valid_session`, `start_session`; tests for both JSON/form login, malformed timestamps, expiry boundaries and credential reauthentication |
| T15/T26 password guessing and resource abuse | Existing login IP limit retained. One normalized-email bucket shared across both login endpoints limits rotating-IP attempts. Registration, password change and bootstrap are throttled before expensive hashing. | `login_account_key`, `credential_action_key`; distributed-source and cross-endpoint limit tests |
| T15/T26 Buyer request abuse | Coupon preview and checkout retain separate IP limits and add separate per-Buyer limits; rotating IPs does not replenish a Buyer's budget. Counter keys use HMAC identifiers, not raw email input. | `routes.py`, `checkout_routes.py`; `test_buyer_rate_limit_survives_ip_rotation` |
| T17 Admin availability | Self-suspension returns a 409 business-state conflict after central authorization and the locked actor recheck. No account/session state changes; a structured denied Admin operation is logged. Other-account suspension remains available. | `accounts.operation`; `test_admin_self_suspension_is_rejected_without_revoking_the_session` |
| T14/T28 browser injection | Bound SQL and Jinja escaping retained. New checkout name/description and catalog search-attribute tests use stored/reflected markup. Controller output continues to use `textContent`; no inline-script CSP relaxation. | `test_checkout_page_escapes_stored_product_name_and_description`; `test_catalog_search_attribute_is_escaped`; existing catalog and controller tests |
| T13 browser mutations | Global CSRF, cookie HttpOnly/SameSite, post-login token rotation and authorization remain. JSON/form login and logout reject unexpected fields. Secure cookie behavior is tested for the HTTPS configuration. | `test_http.py`; account hardening HTTPS and field-allowlist tests |
| T23/T25 credentials and personal data | Agreed 12-128 character passwords, untrimmed and explicitly scrypt-hashed for registration/password/bootstrap. User responses omit hashes, phone and session version. Account audit records use server-selected IDs/codes; no credentials/addresses. | `accounts.py`, `auth.user_json`, `audit.py`; hash/response/audit tests |
| T23/T36 secret separation | Marketplace startup rejects equal configured session, gateway-authentication or payment-signing secrets, without echoing their values. Generated local secrets remain independent. | `create_app`; `test_marketplace_rejects_reused_configured_secrets` |
| T12/T18/T29 retry integrity | Previous review fixes preserve an uncertain checkout key across later errors and allow saved-item retries after reload/sellout, with original address re-entry. Server phase metadata distinguishes pre-charge from post-charge failures. Stale quote responses cannot replace current-cart information. | `account_ui.test.cjs` (26 tests); checkout fake-backed tests; `JOUD_VALIDATION.md` |
| T34 seed/reset safety | Repeat seed preserves changed credentials, Admin identity, session revocation, stock and counters. No restore process or database dump is introduced. | Existing seed tests plus post-logout repeat-seed regression |

## Exact behavior changes

- Eight-hour absolute session maximum. Tests/app configuration may shorten it through
  `AUTH_SESSION_MAX_AGE_SECONDS`; invalid values and values over 28800 fail startup.
  Old cookies lacking the timestamp must sign in again after deploying this change.
- Logout means **sign out everywhere for this account**. This uses the existing
  account-version column rather than adding a per-browser session table/migration.
- Login remains 5/minute/IP per endpoint, with an additional shared 10/15-minute
  email budget across API/form login. All attempts count. Temporary throttling is
  not a permanent account lockout, but can deny legitimate new logins during abuse.
- Registration: 10/hour/IP. Password change and bootstrap: 5/15-minute/account
  per endpoint. Coupon preview: 20/minute/IP and Buyer. Checkout: 10/minute/IP and
  Buyer. Existing unknown-field validation and response/status contracts remain.
- Admin self-suspension is a 409 state conflict; role grants/P1-P4 assignments remain
  in the unchanged central configuration. The endpoint does not invent staff roles
  or copy permission matrices. This is a deliberately documented lockout safeguard.
- Configured session, gateway-authentication and payment-signing keys must be
  distinct; startup rejects reuse. Missing gateway keys remain compatible with the
  honest integration-pending starter and are not replaced with insecure defaults.
- HTML login no longer truncates an oversized email into a valid account identifier.
  Registration also rejects normalized emails that expand past the database limit.

## Review and verification

Run `python -m ruff check .`, `python -m ruff format --check .`, `python -m pytest`,
and `node --test tests/account_ui.test.cjs`. Local Python execution uses the already
documented Python 3.11 compatibility environment; supported Python 3.12/pinned
dependency validation is provided by the required GitHub CI jobs on the latest head.

`tests/test_account_hardening.py` includes a marked PostgreSQL test which creates a
unique test account on a dedicated migrated `TEST_DATABASE_URL`. It proves that a
cookie accepted by a separate app instance is rejected after committed logout in
the first instance. Cleanup deletes only that test-owned user. Local absence of a
test URL is a skip, not passing PostgreSQL evidence.

Self-review checked lock/revocation ordering, copied cookies, reauthentication age,
cross-IP/cross-endpoint counters, explicit field allowlists, safe output, Admin
lockout, seed persistence and existing checkout behavior. This is the authoring
chat's review; the repository's separate AI diff review is still required before merge.

## Remaining boundaries and handoff

- No real TLS host/domain was supplied. Local Compose intentionally uses loopback
  HTTP and demo fixtures. HTTPS Secure-cookie configuration tests are not a deployed
  TLS certificate/transport verification. Public deployment needs T23 secret/default
  credential and TLS checks; no public-deployment security sign-off is claimed.
- Keep scrypt as agreed in `CONTRACTS.md`; the PDF's suggested Argon2id migration is
  not treated as a missing plaintext-password fix or an authorization to rewrite all
  existing password hashes. No extra password provider or dependency was introduced.
- No per-human identity proof, phone/email verification or KYC is added. T27 remains
  the team's explicitly unresolved per-Buyer versus per-person business decision.
- Runtime database least privilege, log retention/rotation/immutability, supply-chain
  and restore procedures remain shared owner work. New limits still use the existing
  single-process store and are not a distributed DDoS defense.
- Rendered-page tests and controller doubles do not certify every future Seller/order
  page or replace real-browser/live-payment integration. Real inventory, coupons,
  gateway persistence, signed live results, shipping/delivery and order history retain
  their existing owners and integration requirements.
- Handoff: Zakaria should review the auth/session contract changes; Abd Rahman and
  Mhamad should preserve the added per-Buyer limits when their handlers evolve. No
  external messages were sent, schemas changed or teammate feature stubs replaced.


## Local verification results

Final frozen-code run on November 19, 2026: **579 Python tests passed, 10 PostgreSQL
tests skipped** in the documented Python 3.11 compatibility environment. The new
hardening file contributes 38 passing local cases and one dedicated PostgreSQL
case. All **26 controller tests** passed. Ruff lint/format checks, all five OpenAPI
contract tests and `git diff --check` passed. The original copied-cookie reproducer
now reports 204 for logout, 401 for the original browser and 401 for the copied cookie.

The latest pushed head must also pass `quality`, `postgres` and `compose-smoke` in
GitHub CI; local skips are not substituted for those results. Self-review found no
remaining blocking issue in these changed account/control paths. Real payment
integration, deployment controls and the separate pre-merge reviewer remain outside
this evidence. This report does not mark all Word-model threats closed.
