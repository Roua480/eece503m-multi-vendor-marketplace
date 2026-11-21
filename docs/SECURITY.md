# Agreed marketplace threat model

The team's shared threat model is [Marketplace Threat Model v2](threat_model/Marketplace_Threat_Model_v2.pdf),
dated November 21, 2026. It replaces the earlier lecture-based shared model,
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
Use the PDF's flow IDs F1-F9 and boundaries TB1-TB4; section 3 maps the earlier IDs.

The [checkout member report](threat_model/checkout_member4.md) is retained as
supporting evidence referenced by the PDF appendix, not a second shared model.
Its historical scores, status and commands must be checked against the PDF and
current code before reuse. The PDF's appendix reference to
`docs/threat_model/THREATS.md` now leads to a register-location notice.

The uploaded PDF is preserved unchanged. Future model revisions should replace
the agreed PDF deliberately and update these links; keep evidence updates in
feature PRs without creating a competing threat register.
