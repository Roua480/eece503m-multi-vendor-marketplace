# Implementing the agreed threat model

December 1 Finance follow-up: the user requested correction of the confirmed
in-flight revocation race. `coupon_routes.py` now locks/reloads the actor and
uses `authorize_account` before creation. Current validation is recorded in
ACCEPTANCE.md. Earlier W3/Finance-open labels refer to their dated baselines.
Mhamad retains component ownership.


Read [Marketplace Threat Model v2](Marketplace_Threat_Model_v2.pdf) before coding.
This handoff points into that PDF; it adds no separate register or risk decisions.
The November 30 revision's section 9 gives actual code/tests, evidence layers and
threat owners; section 12A records completed and still-open W1-W6 items.
Ownership remains as assigned in [OWNERSHIP.md](../OWNERSHIP.md).

December 1 user-authorized extension: Joud implements optional product images
and T43 (decoder/upload boundary), with related T01/T07/T13/T14/T25/T26/T42 image
cases. The current PDF section 1 and
[image-feature evidence](evidence/2026-12-01-images/RUN.txt) record the local tested
code baseline and limits. Roua retains product/Seller ownership; Zakaria central
policy coordination and Abd Rahman marketplace head coordination remain unchanged.
This is an explicit scope change to A6, not a new arbitrary-file/URL/shell feature.

The shared full-main rerun is captured in
[the evidence archive](evidence/2026-11-30/RUN.txt) and
[acceptance evidence](../ACCEPTANCE.md#november-30-full-main-security-rerun-and-threat-model-revision).
It does not imply each owner executed or approved that rerun. W1/W2/W4/W5/W6
have current passing evidence. W3 remains partial because Mhamad's Finance
coupon-create locked actor/session recheck and final denial evidence are open.
T41/T42 are implemented mitigations. Section 12B operational decisions and
irrecoverable T40 reconciliation remain explicit; older dated handoffs below
retain their original execution scope.

| Member | Required focus from the PDF |
| --- | --- |
| Joud | Account field allowlists, sessions/suspension, Admin bootstrap and separation of duties (T06, T07, T13, T15, T17); fill named account tests for W6; escaping tests for owned pages (W5). |
| Zakaria | Central policy/configuration, trusted attributes, fail-closed route coverage and audit (T01-T06, T16, T17); coordinate platform evidence and section 12B decisions with affected owners. |
| Roua | Ownership, draft/verification, inventory locks, seller views/shipping and minimal responses (T01, T02, T04, T09, T14, T16, T20, T25); real handlers under W3 and page tests under W5. |
| Abd Rahman | Checkout integrity, single transaction, pricing, payment bindings, retry/recovery and concurrency (T03, T08-T12, T18-T21, T40); integrate W2, rerun real-module races/attacks under W4. |
| Mhamad | Finance/coupon handlers, UTC validity, once-per-buyer/global caps, discount math, minimal responses and audit (T10, T15, T16, T19, T20, T25, T27); W3 plus real coupon race evidence. |
| Nour | Persisted gateway charges/replay (W1), verified gateway client (W2), Buyer orders/delivery (W3), payment audit and minimal responses (T01, T04, T11, T12, T16, T18, T25, T40). |

Everyone preserves CSRF, rate limits, safe logs, strict validation and the central
policy. Add an escaping test for each new page (W5). Follow each owned row of
section 9 as well as this focus list.

## Feature evidence

1. Identify affected PDF threats and flows; implement their contracted controls.
2. Add named positive and negative tests. Record code references, exact commands,
   outcomes and remaining limits in the PR and [ACCEPTANCE.md](../ACCEPTANCE.md).
3. Distinguish unit, route gate, contract fake, PostgreSQL and real end-to-end results.
   Repeat section 11 attacks with real modules before claiming integration is proven.
4. Update [STATUS.md](../STATUS.md) and OpenAPI `x-status` when the feature changes.
   A model document or a passing foundation test does not complete a stub.
5. Keep the cross-database charge/commit gap (T40) explicit; a marketplace rollback
   cannot undo a committed gateway charge.

Section 12B decisions need a recorded outcome and reason. Section 12C C1-C5 are
optional recommendations, including Admin self-suspension (T41) and suspended
seller listings (T42). Do not mark proposals accepted or change contracts implicitly.

The PDF snapshot predates this branch. Recheck all "Verified" and "Team reports
done" claims against current code/tests. After real modules land, run the section
11 live attacks and required PostgreSQL/integration checks together. Zakaria
coordinates final assembly; each member remains responsible for their evidence.

## Roua inventory handoff evidence

The focused backend inventory implementation and named T01/T02/T04/T09/T14/T16/
T20/T25 (also T21/T40) evidence are in
[ACCEPTANCE.md, Inventory service evidence](../ACCEPTANCE.md#inventory-service-evidence-roua-codexroua-inventory-november-22-2026).
Checkout tests now use real inventory and coupons; only the gateway remains fake.
This does not complete Seller handlers, pages, shipping or W4 real-gateway attacks.
See the validation results there before treating a test as executed evidence.

## Roua product API evidence

The four Seller product JSON APIs now have code/test/evidence references under
[Seller product backend evidence](../ACCEPTANCE.md#seller-product-backend-evidence-roua-codexroua-product-api),
covering T01/T02/T05/T06/T07/T09/T13/T14/T16/T20/T21/T25 and historical price/name
snapshots. PostgreSQL tests distinguish direct inventory contention from checkout
with a fake gateway. Seller pages, shipping, full gateway integration and W4 live
attacks remain pending. The user-reported separate AI review, the author's
before/after reproductions, T16 locked-denial correction and explicit absolute-stock
PATCH race are recorded in the acceptance follow-up. The user subsequently
reports that a separate follow-up review confirmed both fixes with no new blocker:
147 tests passed and 11 PostgreSQL tests skipped. These results are distinguished
from the author's 866-pass Linux run and real PostgreSQL evidence; the exact
reviewer command/model was not supplied.

## Roua Seller order and shipping evidence

[Seller order backend and shipping evidence](../ACCEPTANCE.md#seller-order-backend-and-shipping-evidence-roua-codexroua-seller-orders)
records T01/T04/T05/T06/T07/T13/T14/T16/T20/T21/T25 controls, fixture-based route
tests and real PostgreSQL lock-wait races. The concurrent-shipping test requires
one successful transition, one P4 denial, one post-commit event and no tracking
overwrite. No gateway or checkout fake is used for this feature's tests. The
[Buyer W3/W5 evidence](../ACCEPTANCE.md#buyer-orders-and-delivery-evidence-nour-w3w5)
supersedes the historical Buyer gate-only coverage from this handoff. Seller
HTML remains deferred. Roua reports an independent review with no blocking
defects: Windows 898 passed and 56 PostgreSQL skips, distinct from the
author-reported Linux 954 passed including 56 PostgreSQL cases. The optional
serialization optimization is deferred. Roua's results cover Seller shipping.
The later Buyer evidence covers ship/deliver from a persisted order fixture.


## November 23 SMS and checkout addendum

The agreed PDF now includes pages 32-34 describing optional SMS flows and the
external TB-SMS boundary, phone/HMAC/challenge data, SMS-cost abuse, T07 revocation
and expiry rechecks, and T12/T40 recovery limits. Original T01-T27/T40-T42 IDs and
section 12B decisions are unchanged. Read this appendix when integrating SMS,
checkout or coupon changes; executed results remain in ACCEPTANCE.md. The source
is SMS_ADDENDUM.txt, not a competing threat register. Joud's session/UI correction
also affects Abd Rahman's checkout and Mhamad's coupon conflict behavior; their
public helper signatures and checkout-only transaction ownership are preserved.

## Nour Buyer orders and delivery evidence

[Buyer orders and delivery evidence](../ACCEPTANCE.md#buyer-orders-and-delivery-evidence-nour-w3w5)
records W3 and W5 for Nour's Buyer feature, including T01/T04/T05/T06/T07/T13/T14/
T16/T25 and checklist items 5, 7, 13 and 14 from section 11 exercised through
real route tests. PostgreSQL tests observe actual row-lock waits and check the
committed transition and audit event. The lifecycle starts from an order fixture.
W1/W2 and A13/T12/T40 gateway and checkout recovery are separate work.


## Roua Seller pages W5 evidence

The `/seller` and `/seller/orders` stubs are replaced on `codex/roua-seller-ui`.
[Seller pages and escaping evidence](../ACCEPTANCE.md#seller-pages-and-escaping-evidence-roua-w5)
maps T01/T02/T04/T05/T06/T07/T13/T14/T16/T25 to the rendered-page and
controller tests. Forms reuse the existing locked product/shipping handlers;
this work adds no checkout, payment or inventory transaction behavior.
T42 and real-gateway W4 evidence remain separate work with Abd Rahman.
The November 27 [independent diff review](../SELLER_UI_REVIEW.md) found and fixed
stale stock/price resubmission on unrelated product edits (T09/T19/T20) and the
Seller-page error media-type documentation. Browser visual verification remains
with the user; executed checks and CI evidence are recorded separately.

## Nour payment gateway and client

W1 uses the gateway database's unique key to arbitrate writes and the persisted
request hash to decide replay or conflict. W2 verifies the signed envelope and
all bindings before returning a payment to checkout. Checkout keeps ownership of
the marketplace commit and its payment audit (T11, T12, T16, T18, T25, T40).
See [gateway acceptance evidence](../ACCEPTANCE.md#nour-payment-gateway-and-client)
for real HTTP/PostgreSQL verification with PR #15's durable binding and PR #16's
Buyer lifecycle. The gateway can retain a charge without a marketplace payment
(T40). The payment audit supports reconciliation by charge ID. Abd Rahman owns
the final W4 checkout and Section 2 integration evidence.

The [combined PRs #18–21 evidence](../ACCEPTANCE.md#w1w2-on-merged-prs-1821)
maps T12/T40 to gateway-backed lease fencing, permanent retirement, bounded
duplicate waits and frontend retention without retirement proof. Abd Rahman
and Joud own the checkout and UI controls. Final independent review and CI
remain pending for the integrated head. A charge without a marketplace payment
remains a reconciliation case.


## T42 catalog follow-up (November 29, 2026)

The team chose mitigation for T42, superseding only the PDF's optional/open T42
wording. Abd Rahman's locked checkout control is merged in PR #29. Roua's separate
catalog/search/direct-product and checkout-selection filters in PR #31 use current DB
Seller suspension and retain central P1/session rules. No publication mutation or
checkout change is included. Evidence is in ACCEPTANCE.md under "T42 catalog
visibility"; the current split's review limits are in T42_CATALOG_REVIEW.md.
PR #31 records its latest-head CI and merge status; the fresh independent Codex
review found no actionable findings. Final combined browser/submission evidence
is not implied by prior rehearsal. T12/T40 same-key recovery and manual reconciliation
remain with the merged checkout owner. The v2 PDF stays the single threat register.
