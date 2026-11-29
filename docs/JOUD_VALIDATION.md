# Accounts, Admin and Buyer checkout UI

> Historical feature report: current threat IDs and evidence are in [ACCEPTANCE.md](ACCEPTANCE.md) against the agreed [v2 PDF](threat_model/Marketplace_Threat_Model_v2.pdf). SMS support now includes migration 0003; statements below about no schema changes describe the earlier implementation.

Implemented on `feature/accounts-admin-checkout`; merged in
[PR #12](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/12), AI-assisted.
The [final Joud evidence index](ACCEPTANCE.md#joud-final-accountsession-and-checkout-evidence-november-29-2026)
links the later merged audit and checkout recovery corrections; it supersedes
the historical key-release and integration-pending descriptions in this report.
No database schema or teammate service interfaces changed.

## Behavior and handoff

- `/register` submits exactly name/email/phone/password to the existing registration
  API. The API normalizes email, hashes the untrimmed password and creates only Buyer.
  Registration does not log the user in. Duplicate normalized email returns 409.
- Password changes verify the old password, increment session version, retain only
  the changing session and preserve any Admin bootstrap restriction.
- Seller applications add Seller while keeping Buyer and start Unverified. Repeated
  applications return 409 without changing the store or verification state.
- Admin bootstrap requires the current password and replacement of both credentials.
  Reuse of either default is rejected, even after a separate password change.
  Bootstrap cannot run again once complete. Existing stable seed identities prevent
  recreation of the default Admin when fixtures are seeded again.
- Admin verification, suspension and reactivation reload/lock current account rows,
  repeat central authorization and emit the Admin audit helper after commit.
  Suspension increments session version; reactivation never revives old cookies.
  These operations accept no body or an empty JSON object; supplied fields are rejected.
- `/checkout` lists available Published products other than the Buyer's own products.
  The UI selects quantities from one seller, accepts address/optional coupon/exact
  test card label, previews coupons and submits the existing checkout contract.
  It displays the returned order status/total, including declines and replays.
- Browser requests obtain CSRF tokens from the server. Scripts are local files and
  run under the existing CSP without inline-script exceptions. Templates retain
  escaping and API output enters the page through `textContent`.
- A pending checkout key, SHA-256 request fingerprint and recoverable request
  (item IDs/quantities, optional coupon and simulated test-card label) are retained
  in tab-scoped session storage, scoped by Buyer ID. Shipping addresses, credentials,
  and real card data are not stored. An explicit retry control uses the saved items
  even if they disappeared from the catalog; the buyer re-enters the original address
  and the fingerprint must match. Changes to an uncertain attempt are blocked.
  A first request's confirmed pre-charge rejection permits correction; later errors
  never discard an earlier uncertain key. Validation phase comes from the server
  rather than assuming every 422 is uncharged. Returned orders store only ID, status
  and total so reload can show the outcome; starting another purchase is explicit.
- Buyer password change, seller application and logout controls are on `/checkout`.
  Admin and Finance remain API-only, as required by the brief.

Inventory and gateway modules are still owned by Roua/Nour. Coupon preview and
redemption are owned by Mhamad. Their 501 responses are displayed as unavailable
integration; the UI does not manufacture a successful order, price or discount.
Buyer order history remains Nour's route. No external notifications were sent.

## Reproducible checks

With the supported Python 3.12 runtime and pinned requirements installed:

```sh
python -m ruff check .
python -m ruff format --check .
python -m pytest
node --test tests/account_ui.test.cjs
```

`tests/test_accounts.py` exercises real Flask handlers with SQLite, not sentinel
handlers. The Node tests execute the actual browser controller with DOM/HTTP doubles;
they do not establish a real-browser or live-payment end-to-end result.

Local execution results are recorded below after verification. PostgreSQL locking,
Compose smoke, the pinned Python 3.12 suite and independent AI diff review must pass
before self-merging; none is implied by compatibility checks.

### Local results, November 19, 2026

- `python -m ruff check .` and `python -m ruff format --check .`: passed.
- `.local/system-tests/Scripts/python -m pytest -q`: **537 passed, 9 skipped**.
  This is a Python 3.11 compatibility run reusing installed working libraries
  (including SQLAlchemy 2.0.45), not the pinned Python 3.12 CI environment.
  All five OpenAPI tests and all 24 account tests passed in this run.
- `node --test tests/account_ui.test.cjs`: **6 passed**, including coupon preview
  totals and duplicate-click suppression. `node --check` also passed.
- `git diff --check`: passed. The pre-existing oversized-request test now uses
  short explicit case IDs; otherwise Windows rejects pytest's environment variable
  containing its 70,000-character auto-generated test name before execution.
- PostgreSQL's nine tests skipped because dedicated test database URLs are unset.
  Docker's engine is unavailable locally, so Compose smoke was not run.
- The pinned install cannot run on the host's Python 3.11. A project-local 3.12
  runtime downloaded successfully, but Windows application control blocks that
  executable. A separate compatibility environment could not load freshly downloaded
  SQLAlchemy native extensions under the same control. The successful environment
  uses the machine's working libraries plus missing test packages; dependency files
  were not changed to accommodate this machine.
- Added the Node controller tests to the existing CI quality job. CI has not been
  run remotely. Self-review completed; separate AI diff review remains pending.

## Threat traceability and negative scenarios

| Flows/threats | Attack and expected safe outcome | Control/evidence |
| --- | --- | --- |
| F01/F04; T06/T07/T13 | Register with roles, staff flags or verification fields: 422; ordinary account remains Buyer only | `accounts.body`, `registration`; `test_registration_rejects_malformed_and_privileged_fields` |
| F01/F04; T06/T07 | Change password with wrong current credential: 401 and no mutation; valid change revokes other sessions | `password_change`, version-bound `refresh_session`; `test_password_change_revokes_other_sessions_and_keeps_current` |
| F04; T13/T17 | Repeat a verified Seller's application: 409 without resetting verification or creating another account | Locked `seller_application`; `test_seller_application_retains_buyer_and_reapply_does_not_reset` |
| F04; T07/T17 | Bootstrap using either default or conflicting email: denied, reset restriction remains; non-Admin calls denied | `bootstrap`, central RBAC; `test_bootstrap_failure_preserves_restriction`, `test_non_admin_cannot_operate` |
| F04; T07/T17 | Reuse suspended cookie after reactivation: 401; old default Admin session after bootstrap: 401 | Locked account mutations and version increment; `test_admin_verify_suspend_reactivate_and_audit`, `test_bootstrap_unlocks_admin_revokes_sessions_and_seed_preserves` |
| F12; T15/T25 | Send unrequested account data or inject script through names/store fields: rejected fields, escaped templates, minimal User schema, text-only output | Exact body allowlists, `user_json`, Jinja and local JS; account tests inspect safe output |
| F12; T13/T15 | Forge displayed price/discount/payment result: UI never submits these fields; server remains authoritative | Existing checkout contract; `account_ui.test.cjs` checks exact request fields and mixed-seller/quantity rejection |
| F12; T06/T07 | Repeat payment after lost response: same key; mutate request while uncertain: blocked | Tab-scoped key/request hash; Node retry/reload test; server checkout idempotency remains authoritative |
| F04; T17/T25 | Admin mutation without a corresponding committed event, or secrets in events | Post-commit `admin_operation`; `test_admin_verify_suspend_reactivate_and_audit` checks all actions and credential absence |

T23 transport and demo credential exposure remain shared deployment work. Demo seed
is explicitly gated by `ALLOW_DEMO_SEED=true` outside tests; use synthetic data on
the documented local loopback setup. Do not enable demo seed on a public deployment.
No public TLS deployment or secret rotation was performed. T25 retention/disposal
and T15/T27 multiple-account discount abuse remain team decisions; email uniqueness
does not prove a unique person. This implementation does not silently accept those risks.


## Review fixes, November 19, 2026

Self-review reproduced three controller bugs: lost-response then rejected retry
forgot its key; reloading after a last-unit purchase lost the recoverable selection;
an old coupon preview could overwrite the current cart's display. All three were
fixed with behavior-based regression tests in `tests/account_ui.test.cjs`.

The follow-up review also checked failures after gateway invocation. Checkout now
marks service validation/authorization errors with `payment_attempted` using its
existing transaction trace. The route exposes that boolean through the existing
optional error-details field. This small compatible addition is a handoff for
Abd Rahman and Nour; no teammate architecture or helper interface was replaced.
No external notifications were sent. `tests/test_checkout.py` covers validation and
permission errors both before and after a fake gateway call, plus replay after a
last-unit product disappears from the checkout page. Assertions verify no second
charge, no extra order and no negative stock; this is SQLite/contract-fake evidence.

The 26 Node tests cover the three original findings, all six retry rejection statuses,
pre-charge versus post-charge validation, empty/mismatched recovery address, saved
card/coupon binding, legacy key preservation, storage failures, confirmed-order reload,
unresolved new-order prevention, reversed preview response order and stale preview
errors after payment. Lint, formatting and JavaScript syntax checks passed.

Self-review found no remaining blocker in the updated paths after these checks.
This is the authoring chat's review, not the separate reviewer required before merge.
Existing legacy fingerprint-only entries cannot reconstruct items already absent
from the catalog; their key is preserved and the UI directs the buyer to recover the
original selection or inspect orders. Clearing browser storage or closing the tab
still removes local recovery data. Backend idempotency remains authoritative, and
real inventory/gateway/coupon and Buyer-order integration must still be rehearsed
when the respective owners' modules land. No real payment end-to-end result is claimed.

Final local rerun after the fixes: **541 Python tests passed, 9 PostgreSQL tests
skipped**, using the documented Python 3.11 compatibility environment; **26 Node
tests passed**. The five OpenAPI checks, lint and formatting checks passed.
The previous pushed head passed all three GitHub CI jobs; the new head must be
checked again after pushing. Local Docker startup and smoke were also verified
after the initial implementation; the running images need rebuilding for these fixes.

## Subsequent Word-model review

See [ACCOUNT_SECURITY_REVIEW.md](ACCOUNT_SECURITY_REVIEW.md) for the newer logout
revocation, eight-hour absolute session limit, account-aware limits, Admin
self-suspension safeguard, escaping/tampering tests and execution evidence.
Historical counts above describe their original source snapshot.
