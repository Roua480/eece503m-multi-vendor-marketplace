# Agreed marketplace threat model

The team's shared threat model is [Marketplace Threat Model v2](threat_model/Marketplace_Threat_Model_v2.pdf),
revised December 1, 2026 against the tested implementation baseline recorded once
in its section 1. The optional image extension subsequently merged in PR #36;
PR #37 integrated the threat-model corrections. Historical local evidence does
not establish CI on a later submission commit.
It replaces the November 19 implementation snapshot and dated
November 23 status statements while preserving threat IDs, original inherent-risk
scores, shared authorship and implementation ownership. Earlier versions remain
in Git history; do not use them as a second implementation baseline.
The document is presented as one threat model without revision notes. Section
numbers 1-12, threat IDs, risk scores, evidence and open decisions are unchanged.
Section 1.2 describes how the model was developed, section 12B decisions are
numbered D1-D7, and the appendices are A (endpoints), B (ownership), C (SMS and
checkout recovery) and D (product images).

The [editable HTML](threat_model/Marketplace_Threat_Model_v2.html) is the source of
the same PDF. [Traceability data](threat_model/traceability.json), the
[endpoint inventory](threat_model/endpoint_inventory.json) and the
[captured image-feature evidence](threat_model/evidence/2026-12-01-images/RUN.txt) support it;
they are not separate threat registers. To regenerate the PDF, see the documented
Playwright/browser settings in `scripts/build_threat_model.cjs`.
Run `python scripts/validate_threat_model.py` to check IDs, code/test references,
captured passing cases and the endpoint inventory before rendering an update.

## Before writing code

Read the PDF, especially section 9 (controls, code, tests and owners), section 11
(live attacks), and section 12 (required work, decisions and recommendations).
Use [Team actions](threat_model/TEAM_ACTIONS.md) to find your responsibilities.
The PDF's section 8 is the only threat register: T01-T27 retain their meanings;
T40-T42 cover charge-without-order recovery, Admin self-suspension and suspended
sellers' listings. Do not reuse earlier draft IDs T28-T37.
T43 adds the newly requested raster-image decoder/upload boundary. A6 is reopened
for this feature; user-selected URLs, arbitrary files and runtime shell commands
remain outside the permitted application surface.

`Project_2026.pdf` remains the assignment authority. [CONTRACTS.md](CONTRACTS.md),
[OpenAPI](openapi.yaml) and [authorization configuration](../config/authorization.yaml)
still define implementation choices. The threat model does not silently change
payloads, policy assignments, schema or ownership. Section 12 distinguishes
completed controls from remaining work and unapproved proposals. T41/C1 is an
implemented safeguard; the team chose mitigation for T42/C2 and both halves are
merged. Other section 12B proposals remain open until the team records a decision.

## Finance revocation follow-up (December 1)

The user-requested Finance coupon-create correction supplements the model's
recorded image-feature baseline. The model records the control and its tests under
T07 and T16 in section 9; historical Finance-open labels predate this change. The refreshed
actor/session recheck and final denial audit passed all four real PostgreSQL
lock-wait regressions; see ACCEPTANCE.md and the finance evidence archive.
Independent review and latest-head CI remain separate requirements.

## Evidence and current status

Section 9 now names actual code, passing tests, coverage, owners and residual
limits for all 31 threats. Its references were checked against source and captured
JUnit results. Shared real-module checkout results are recorded once in section 11:
decline preserves stock/coupon use, last-stock/coupon races have one winner, and
retries have one charge with a matching order. [Image-feature evidence](ACCEPTANCE.md#december-1-optional-product-images)
records the fresh full run and its scope. The earlier
[November 30 main run](ACCEPTANCE.md#november-30-full-main-security-rerun-and-threat-model-revision)
retains its historical baseline. Fakes, rendering tests, PostgreSQL tests, live HTTP probes and
historical browser/CI reports remain distinct evidence layers.

## Optional product-image upload boundary

The user authorized optional Seller photos on December 1. This adds protected raw
JPEG/PNG/WebP PUT, no-body DELETE and visibility-controlled image GET, not a
general file host. See [the contract](CONTRACTS.md#optional-product-images-user-authorized-extension-december-1-2026).
Validation/re-encoding is in `marketplace/product_images.py`; canonical JPEG bytes
live in a bounded `product_images` row, never a user-named public file. Metadata
and trailing payloads are discarded. GIF/SVG/animation, malformed content, spoofed
MIME, oversized dimensions/bytes and compressed PNG metadata are rejected.

The owning Seller's current P1/P2/session and CSRF checks, serialized storage
quota, IP/account upload budgets and private/no-store read behavior are tested.
No-image and removal flows retain the generic illustration. Both the original
64 KiB JSON limits and all checkout/payment controls remain active. Native
decoders still need patching; no antivirus, independent decoder-process sandbox,
visual personal-data redaction or distributed/global capacity guarantee is claimed.
Pillow's [verify/load API](https://pillow.readthedocs.io/en/stable/reference/Image.html#PIL.Image.Image.verify)
motivates verifying structure and reopening for full decoding rather than trusting
MIME or a filename alone.

Finance coupon creation's final locked actor/session recheck is implemented
and merged in PR #34; the historical Finance-open labels predate that fix.
Log access/retention, runtime DB privilege, deployed TLS, supply-chain residuals
and unique-human coupon eligibility are not marked accepted without a recorded
team decision. T40 recovery is tested, but irrecoverable charges still need manual
reconciliation. Passing tests are not a complete penetration test.

For each feature PR, record the PDF threat IDs, abuse request/sequence, expected
safe outcome, control code, exact test command/name and result, evidence layer,
and remaining limitations in [acceptance evidence](ACCEPTANCE.md) and the PR.
Update STATUS and endpoint `x-status` only when implementation actually changes.

The [November 23 Section 2 integration evidence](SECTION2_INTEGRATION.md) maps
central policy/audit hardening and real-handler tests to this PDF's existing IDs.
It records remaining owner gaps and decisions; it is an evidence appendix, not
a replacement model, second register or change to the PDF's ratings.
Use the [submission evidence and demo checklist](SECTION2_INTEGRATION.md#submission-evidence-and-demo-checklist)
for the rehearsed commit, the final demo sequence and remaining checks.
Use the PDF's flow IDs F1-F9 and boundaries TB1-TB4; [THREATS.md](threat_model/THREATS.md) maps the earlier IDs.

The [checkout member report](threat_model/checkout_member4.md) is retained as
supporting evidence referenced by the PDF appendix, not a second shared model.
Its historical scores, status and commands must be checked against the PDF and
current code before reuse. `docs/threat_model/THREATS.md` is a register-location
notice that also maps identifiers used in earlier drafts.

The November 23 [SMS_ADDENDUM.txt](threat_model/SMS_ADDENDUM.txt) remains historical
source. Current SMS architecture and limitations are integrated into section 3,
T07/T15/T25/T27 and appendix C. Its older key-release rule is superseded: an
unresolved dispatched key needs valid durable retirement proof or a validated
confirmed order; `payment_attempted=false` alone is insufficient. Do not use the
dated addendum as current recovery guidance. Keep new executed feature evidence
in ACCEPTANCE.md and update the PDF/source together.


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


## PR #36 body-limit boundary correction (December 1)

The service transport limit now includes a bounded 64 KiB framing margin and a
one-byte adjustment for Waitress's exclusive comparison. Application payload
limits remain exactly 3 MiB for image PUT and 64 KiB for existing JSON routes.
The wire envelope, including chunk framing, is still bounded below the spill
threshold; excessive framing gets 413. Historical transport evidence describes
the earlier stricter wire threshold. New parser/application boundary regressions
and current-head CI in PR #36 validate the correction.
