# Agreed marketplace threat model

The team's shared threat model is [Marketplace Threat Model v2](threat_model/Marketplace_Threat_Model_v2.pdf),
dated November 21, 2026, with the November 23 SMS/checkout implementation addendum
on pages 32-34. It replaces the earlier lecture-based shared model,
register, diagrams, attack trees and team checklist. Those versions remain in Git
history; do not use them as a second implementation baseline.

## Before writing code

Read the PDF, especially section 9 (controls, code, tests and owners), section 11
(live attacks), and section 12 (required work, decisions and recommendations).
Use [Team actions](threat_model/TEAM_ACTIONS.md) to find your responsibilities.
The PDF's section 8 is the only threat register: T01-T27 retain their meanings;
T40-T42 cover charge-without-order recovery, Admin self-suspension and suspended
sellers' listings. Do not reuse earlier draft IDs T28-T37.

`Project_2026.pdf` remains the assignment authority. [CONTRACTS.md](CONTRACTS.md),
[OpenAPI](openapi.yaml) and [authorization configuration](../config/authorization.yaml)
still define implementation choices. The threat model does not silently change
payloads, policy assignments, schema or ownership. Section 12C recommendations
(including T41/T42 controls) are proposals, not newly mandatory feature work.
Section 12B proposals remain open until the team records its decision.

## Evidence and current status

The PDF records a November 19 source snapshot. Its "Verified" and "Team reports
done" labels are historical claims, not verification of the current branch.
[STATUS.md](STATUS.md), actual code and named test results establish current
implementation status. Publishing the model does not complete any feature or
close any threat. Contract fakes do not establish real gateway, inventory or
coupon integration, or PostgreSQL concurrency safety with those modules.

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
Use the PDF's flow IDs F1-F9 and boundaries TB1-TB4; section 3 maps the earlier IDs.

The [checkout member report](threat_model/checkout_member4.md) is retained as
supporting evidence referenced by the PDF appendix, not a second shared model.
Its historical scores, status and commands must be checked against the PDF and
current code before reuse. The PDF's appendix reference to
`docs/threat_model/THREATS.md` now leads to a register-location notice.

The original 31 PDF pages are preserved; the user-authorized November 23 update
appends three pages covering the external SMS boundary, phone data, cost abuse,
current session/retry controls and remaining limits. The append-only source is
[SMS_ADDENDUM.txt](threat_model/SMS_ADDENDUM.txt); it is not a second register.
Future model revisions should replace the agreed PDF deliberately and update
these links. Keep executed feature evidence in ACCEPTANCE.md.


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
