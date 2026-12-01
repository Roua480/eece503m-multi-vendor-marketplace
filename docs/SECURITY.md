# Security document

The official submission security document is the 38-page
[Souq Threat Model Final (PDF)](threat_model/Souq_Threat_Model_Final.pdf).
Roua, Mhamad and Joud authored the threat analysis for the team. The
[contribution record](CONTRIBUTIONS.md) credits the six members' implementation
and evidence work.

The report follows the course's four threat-modeling questions. Parts A–D
cover the system, data flows, trust boundaries and threat analysis, including
STRIDE, LINDDUN, attack trees and abuse cases. Part E contains risk
scoring and the consolidated register (T01–T27, T40–T43). Part F maps controls
to code, tests and owners and records residual risks. Part G covers the
verification baseline, live attack results and assignment requirements.
Appendix C extends the analysis to the AWS demonstration deployment, including
its system model, cloud threats and deployment evidence.

## Supporting files

| File | Purpose |
| --- | --- |
| [Marketplace_Threat_Model_v2.html](threat_model/Marketplace_Threat_Model_v2.html) | Editable supporting v2 model with the original section numbering |
| [traceability.json](threat_model/traceability.json) | Machine-readable controls, code and tests per threat for the supporting v2 model |
| [endpoint_inventory.json](threat_model/endpoint_inventory.json) | Every endpoint with its action, policies and owner |
| [evidence/](threat_model/evidence/) | Captured test runs and live attack outputs cited by the model |
| [ACCEPTANCE.md](ACCEPTANCE.md) | Test evidence per feature and threat |

`python scripts/validate_threat_model.py` checks the supporting v2 HTML and JSON
references against the source, captured test results, OpenAPI and
`config/authorization.yaml`. For an optional local export,
`node scripts/build_threat_model.cjs` uses Playwright to render the supporting
v2 HTML to `Marketplace_Threat_Model_v2.pdf`. The repository includes the
separately approved `Souq_Threat_Model_Final.pdf` as its submission PDF.

## Known limits

Part F of the submission document records residual risks. Log access and
retention decisions remain open. The application connects as the database owner,
the local demo uses HTTP on localhost, and container images are unpinned by
digest. The application lacks a personal-data deletion feature. One person
can still use several verified identities for coupons (T27). A charge whose
order can never complete needs manual reconciliation (T40). Product lists
return at most 100 entries, and payment and order lists are paginated. A
complete penetration test remains outside the scope of the recorded checks.
