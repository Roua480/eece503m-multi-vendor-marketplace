# Section 2 integration evidence - November 23, 2026

For the latest status, start with the [submission evidence and demo checklist](#submission-evidence-and-demo-checklist).
The November 23 record below preserves the baseline and evidence from that review.

Owner: Zakaria. Baseline: merged `main` at `65708e6`, including PRs #8-12.
Authority: assignment PDF, current contracts/configuration and the agreed
[threat model v2](threat_model/Marketplace_Threat_Model_v2.pdf), especially sections
9, 11, 12 and the SMS/checkout addendum. This is current implementation evidence,
not another threat register. No PDF scores, risk decisions or owner assignments change.

## Scope and central corrections

Production changes are confined to `marketplace/policy.py`. No feature handlers,
gateway code, schema/migration, permission grants, helper signatures or transaction
ownership change. Endpoint `x-status` values remain accurate and unchanged.

1. **T05, F9:** reject duplicate authorization YAML mapping keys, including duplicate
   actions, roles/policies keys and ambiguous merge overrides. Previously PyYAML's
   default mapping load silently retained the last value. Syntax errors return a
   generic startup error, without echoing configuration content.
2. **T05/T16/T25, F1-F4/F8:** malformed context metadata must not prevent a required
   deny/error record. Resource IDs/types are bounded before logging; unusable
   metadata is omitted, preserving the actual decision, policy and safe reason.
   Previously a missing/raising ID, unhashable ID or oversized product list could
   throw while logging a policy error. Context-loader validation responses retain
   422 and checkout's `payment_attempted=false`, but do not expose exception text.
3. **T07/T16, F2/F3/F4:** HTTP `authorize` rechecks bind the actor to the signed
   session identity and reuse Joud's `valid_session` version/absolute-expiry checks.
   This rejects expiry during Seller product/order lock waits, before mutation.
   RBAC still precedes ABAC. The pure engine and CLI/app-context evaluations remain
   session-independent; caller-owned locking, commit and rollback are preserved.

These are defense and compatibility changes to Section 2's central infrastructure,
not replacement implementations of accounts, inventory, checkout or coupons.

## Current tests and threat traceability

| Evidence | Existing PDF IDs / flows | What it proves and its limit |
| --- | --- | --- |
| `tests/test_policy_integration_hardening.py` | T05/T07/T14/T16/T25; F1-F4/F8/F9 | Duplicate-key startup rejection, safe denial audit under broken context, generic loader errors, signed-actor/version/expiry binding. Broken-loader routes are explicitly test-only; they do not represent completed features. |
| `test_real_account_product_coupon_checkout_and_shipping_policy_audit_handoff` in `tests/test_section2_real_features.py` | T01-T07/T12/T16/T17/T25; F1-F5/F8 | Actual account/Admin verification, Draft/publish, P3 self-purchase denial, Finance coupon creation, preview, checkout/replay, owner-filtered Seller lists, shipping/repeat denial, Finance separation and suspension. Real inventory/coupon modules; only gateway is fake. Independent DB connections observe committed payment/state/Admin/coupon events. It does not prove real gateway persistence or Buyer delivery. |
| `test_real_handlers_do_not_write_when_each_central_policy_errors` | T01-T05/T16; F2/F3/F8 | All four policies deliberately fail on actual merged handler routes: safe denial, deciding policy/reason, unchanged stored order/stock, no success/payment event and zero gateway calls. No handler sentinel is used. |
| `test_real_seller_lock_wait_rechecks_absolute_session_lifetime` in `tests/test_section2_integration_postgres.py` | T07/T16; F3/F5/F8 | Real PostgreSQL product/order lock waits at one second before expiry and exact expiry. Confirms initial allow, then expired denial/audit with unchanged row; valid controls still succeed. Uses real Seller handlers, no gateway or checkout fake. |
| Existing matrix, route, policy and audit tests | T01-T06/T16/T17 | Independent matrix, deny overrides, RBAC short circuit, trusted attributes, safe events and route inventory. Original sentinel tests remain gate-only evidence. |
| Existing owner tests below | T01-T07/T13-T17/T25 | Coverage retained and run with the central change; original owner contributions remain theirs. |

Owner evidence retained includes:

- Joud: `tests/test_accounts.py`, `test_account_hardening.py`,
  `test_account_review_regressions.py`, `test_phone_verification.py`,
  `test_checkout_review_regressions.py`, and `tests/account_ui.test.cjs`.
- Roua: `tests/test_product_api.py`, `test_product_api_postgres.py`,
  `test_seller_orders.py`, `test_seller_orders_postgres.py`, `test_inventory.py`.
- Mhamad: `tests/test_coupons.py`, `test_coupons_postgres.py`.
- Abd Rahman: `tests/test_checkout.py`, `test_checkout_postgres.py`,
  `test_checkout_money_and_input.py`.

The sequential workflow exercises section 11 attacks 3, 4, 6, 7 (shipping),
8 (fake gateway), 14 and 16, plus Seller order IDOR. The
[Buyer W3/W5 evidence](ACCEPTANCE.md#buyer-orders-and-delivery-evidence-nour-w3w5)
supersedes this snapshot's gate-only Buyer IDOR and delivery evidence with
real handlers, PostgreSQL delivery tests, and rendered escaping checks.
Last-unit and coupon races remain separate PostgreSQL evidence. W4 still requires
the real gateway. W6 and other W5 page evidence remain with their owners.

## Required owner follow-ups

| Owner | Finding / action | Completion evidence needed |
| --- | --- | --- |
| Joud - T07/T16, F2/F4/F8 | Implemented on `feature/account-denial-audit`: account/phone, Admin and logout rechecks use a shared account helper that audits an explicit session rejection or delegates the final decision to central `authorize`. Fresh locks, responses and rollback boundaries are preserved. | `tests/test_account_denial_audit.py` covers nine operations with committed version revocation, suspension and absolute expiry, plus valid controls. `tests/test_account_denial_audit_postgres.py` forces real User-lock waits for version revocation and expiry. Tests require 403, unchanged account data, no success/provider call and exactly one final denial correlated to the response. Execution/CI evidence is in ACCEPTANCE.md and the feature PR; unexecuted PG cases are not claimed passed. |
| Mhamad - T06/T07/T16, F4/F5/F8 | Implemented in [PR #34](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/34) (November 28): Finance coupon creation now locks the actor row (`FOR SHARE`, `populate_existing`) and calls Joud's shared `authorize_account` (session checks, then central `authorize`) in the handler's own transaction before `create_coupon`. A denial rolls back, answers 403 and is audited once. `create_coupon` still never commits. | `tests/test_coupons.py::test_coupon_create_rechecks_the_locked_finance_actor` commits a version revocation, suspension or Finance-role removal (or reaches absolute expiry) after the guard. `tests/test_coupons_postgres.py::test_finance_create_waiting_on_the_actor_lock_sees_the_committed_change` forces a real User-lock wait for suspension, version and role, plus a valid control. Both require 403, no coupon, no `coupon_created` event and exactly one final denial correlated to the response. Results are in ACCEPTANCE.md (Coupons and Finance evidence). |
| Nour / Abd Rahman - T11/T12/T18/T40 | PR #15 adds durable checkout recovery. W1/W2 implement gateway persistence and verification. See [real-gateway evidence](ACCEPTANCE.md#nour-payment-gateway-and-client) for the tested recovery, contention and shipping/delivery paths. | Abd Rahman retains final W4 evidence and the broader Section 2 scenario with the real client. Unrecorded charges remain a T40 reconciliation case. |
| Roua - T14 / W5 | Seller pages and escaping tests implemented in PR #20. | `tests/test_seller_pages.py` exercises rendered names, descriptions, historical items, addresses and tracking; `tests/seller_ui.test.cjs` covers mutation requests and feedback. Central actions and SQL owner filters are preserved. See [Seller W5 evidence](ACCEPTANCE.md#seller-pages-and-escaping-evidence-roua-w5) for execution and remaining review/visual/CI limits. |

These gaps were found by reviewing current code, not inferred from the old snapshot.
This Section 2 PR intentionally does not change the owners' handlers. Do not mark
all locked denials, all actor rechecks, all required logging or all live attacks complete.

## Decisions and limits

The user explicitly asked on November 23 to **keep log access/retention open for
the group**. Section 12B's operator-only/container-lifetime proposal is not accepted.
Stdout logs currently rely on Docker/host access; application RBAC does not control
who can read them on the host. No new retention, rotation, immutable archive or
crash-safe outbox is implemented. A sink/host failure can still lose evidence.

Other section 12B decisions (runtime database privileges, transport/deployment,
response privacy/lifecycle, supply chain and T27 residuals) remain with the team.
The SMS addendum selects verified-phone mitigation but leaves its stated limits;
no provider is contacted or configured by this work. Section 12C stays optional
unless separately selected. Existing account hardening is preserved; no password
algorithm, suspended-listing rule or deployment architecture is introduced here.

Full authorization errors remain fail closed. Safe metadata fallback does not
suppress a real audit-sink failure or permit a rejected action. The stdout helper
cannot make an operation and its external log atomic. HTTP rechecks do not fetch
fresh rows or acquire locks on behalf of a feature; calling them at the correct
point remains essential.

## Reproduce validation

```sh
python -m ruff check .
python -m ruff format --check .
python -m pytest
node --test tests/account_ui.test.cjs
python -m pytest tests/test_policy_integration_hardening.py tests/test_section2_real_features.py -q
```

With dedicated migrated PostgreSQL URLs, also run `python -m pytest -m postgres -q`.
This change adds four real-lock PostgreSQL cases, not timing-only SQLite substitutes.
Current executed results and the separate diff review are recorded in
[SECTION2_VALIDATION.md](SECTION2_VALIDATION.md); GitHub's latest-head checks provide
the final `quality`, `postgres`, `compose-smoke` results.

## Handoff message

> I checked Section 2 against the merged features and agreed threat model. I hardened
> central configuration/session rechecks and denial logging, and added real-handler
> integration evidence without changing your feature code or schemas. Please read
> docs/SECTION2_INTEGRATION.md: Joud has a final session-denial audit follow-up,
> Mhamad has a locked Finance actor recheck follow-up, and Nour/Abd Rahman still need
> real gateway integration/recovery. Log retention remains open for our group.


## Joud final account-denial follow-up (November 23)

The original Joud finding above was reproduced: logout returned 403 after committed
version revocation, but only the initial authorization allow was present. The owner
follow-up changes only accounts.py and auth.py in production. A shared account helper now audits an explicit invalid-session denial, or
delegates the final decision to central authorize. It does not perform a second
unaudited session check after the central decision. Phone writes inherit accounts.actor; policy.py is unchanged.

The 39 HTTP cases cover all nine account/Admin/logout/phone operations, three
rejection causes, successful controls and expiry between explicit/central checks. The separate 18 PostgreSQL cases observe
actual User-lock waits before committing version changes or advancing the expiry
clock. See ACCEPTANCE.md for executed results. No payment, Finance, gateway, Seller
page, log retention/access or risk-acceptance change is included.

## November 29 submission follow-up

PR #14 completed Joud's locked session-denial audit work. PRs #16 and #20
added the Buyer and Seller pages. PRs #17 and #26 supersede the earlier
fake-gateway limitation. See [W4 evidence](ACCEPTANCE.md#w4-final-verification-with-all-real-modules-abd-rahman-november-29-2026)
for the real gateway, ownership, shipping, delivery and privacy checks.

T26 now has early per-IP budgets on the POST login, checkout, retirement
and coupon preview routes. The existing view and account limits still run
for requests that reach those checks. Requests within the early budget
retain the normal authorization decisions and logs. An early 429 has a
request ID and occurs before a policy decision. This reduces denial-log
volume on those routes. The default limiter store remains per process.

Use http://127.0.0.1:5000 for the local demo. Finance coupon creation now
rechecks the locked actor/session (Mhamad row above). Log readers and retention remain
open for the group. T40 reconciliation remains manual, and T42 stays with
Roua and Abd Rahman for a team decision or implementation.

## Submission evidence and demo checklist

Status checked November 29 against main at `d06cf25`. The agreed v2 PDF is
the threat register. Use this checklist to find current implementation evidence.
The PDF's [final traceability update](threat_model/FINAL_TRACEABILITY.md) (pages 35-41,
1 December) maps every threat to its current code, tests and residual limits.

| Area | Evidence and status |
| --- | --- |
| T01–T07, T16, T17 | Central authorization and audit in PR #13. Joud completed locked session-denial logging in #14 and consolidated account/session and checkout recovery evidence in #28. |
| T26 | [PR #27](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/27) added early IP budgets for the five POST routes described above. |
| Real gateway and W4 | PRs #17 and #26 delivered real gateway integration and verification. See [W4 evidence](ACCEPTANCE.md#w4-final-verification-with-all-real-modules-abd-rahman-november-29-2026) for the real-gateway Section 2 PostgreSQL scenario. |
| T42 | [PR #29](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/29) merged the checkout suspension check with PostgreSQL race tests. Roua's [PR #31](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/31) contains catalog/search/direct-product visibility and checkout selection; a fresh independent Codex review found no actionable findings; see [catalog evidence](ACCEPTANCE.md#t42-catalog-visibility-roua-november-29-2026). Combined browser verification passed on 6929668 (see below). Check CI again if the submission commit changes. |

### Rehearsal already performed

The clean Docker Desktop HTTP rehearsal and Chromium click-through used
`d6506e9` with fresh databases. The HTTP flow covered Admin bootstrap,
verification and suspension, publication, Finance coupons and payment listing,
checkout replay, fulfillment and audit events. In Chromium, a WELCOME10
preview showed $18.00, a decline produced Failed, a new approved order
remained Paid after reload, the Seller shipped with tracking, and Buyer
delivery persisted after reload. [CI for the rehearsed commit](https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/46271618724)
passed quality, PostgreSQL and Compose smoke. This rehearsal predates PR #29.

### Combined T42 rehearsal on November 29

Tested main at `6929668` in Chromium on a fresh Docker Compose stack.
[PR #29](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/29) provides the checkout guard.
[PR #31](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/31) provides catalog and checkout selection filtering.

- Before suspension, the seeded product appeared in the catalog, search,
  direct product API and Buyer checkout selection.
- After Admin suspension, fresh browser views hid the product and the direct
  product API returned 404. Clicking Pay on the already-open checkout returned
  403. Buyer orders and Finance payments remained unchanged.
- After Admin reactivation, visibility returned and stock matched its original
  value. The new browser checkout produced a Paid order and one marketplace
  payment. The fresh gateway database contained exactly one charge after the run.

[Main CI on the rehearsed commit](https://github.com/Roua480/eece503m-multi-vendor-marketplace/actions/runs/46289420644)
passed quality, PostgreSQL and Compose smoke. Check CI on the exact submission
commit and rerun affected flows if later changes land.

### Submission runbook

1. Record the submission commit and check its quality, PostgreSQL and Compose
   smoke results. On a clean demo stack run `python scripts/dev.py` and
   `python scripts/smoke.py`. Use http://127.0.0.1:5000.
2. In Postman or Swagger use separate Admin and Finance cookie sessions.
   Refresh CSRF after login and Admin bootstrap. Demonstrate seller
   verification, coupon creation and the Finance payment list.
3. In the Buyer browser, preview a coupon and show decline followed by a new
   approved order. Reload to show the saved result. In the Seller session,
   enter tracking and click **Mark shipped**. In the Buyer session, open
   **My orders**, expand **Order details**, click **Confirm delivery**, and reload.
4. Show correlated decisions and business events in the marketplace logs
   with synthetic data. Rerun affected flows after the remaining merges,
   including both T42 controls and the Finance denial regression.

Mhamad's locked Finance actor/session recheck and its denial evidence are in
[PR #34](https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/34) (Mhamad row above; Coupons and Finance evidence in
ACCEPTANCE.md). The Finance list is capped at 100 payments. The group still needs to
decide audit log access and retention and record other section 12B decisions.
T40 reconciliation remains manual for charges whose orders cannot complete.
