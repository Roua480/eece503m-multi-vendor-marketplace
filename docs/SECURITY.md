# Security document

The security document for this project is the
[Multi-Vendor Marketplace Threat Model (PDF)](threat_model/Marketplace_Threat_Model_v2.pdf),
written by Roua, Mhamad and Joud for the whole team. It contains:

- the system model, data flows and trust boundaries;
- STRIDE per flow, LINDDUN for personal data, attack trees and abuse cases;
- risk scoring and the threat register (T01-T27, T40-T43; section 8);
- traceability from every threat to its control, the code, the tests that prove it
  and its owner (section 9);
- requirements coverage, live attack results, residual risks and the team's
  open decisions (sections 10-12), and appendices for endpoints, ownership, SMS and
  checkout recovery, and product images.

## Supporting files

| File | Purpose |
| --- | --- |
| [Marketplace_Threat_Model_v2.html](threat_model/Marketplace_Threat_Model_v2.html) | Editable source of the PDF |
| [traceability.json](threat_model/traceability.json) | Machine-readable section 9: controls, code and tests per threat |
| [endpoint_inventory.json](threat_model/endpoint_inventory.json) | Every endpoint with its action, policies and owner |
| [evidence/](threat_model/evidence/) | Captured test runs and live attack outputs cited by the model |
| [ACCEPTANCE.md](ACCEPTANCE.md) | Test evidence per feature and threat |

`python scripts/validate_threat_model.py` checks that every threat, code reference and
test named in the model exists, matches the captured passing results and agrees with
the OpenAPI file and `config/authorization.yaml`. `node scripts/build_threat_model.cjs`
rebuilds the PDF from the HTML source (it needs Playwright; see the script header).

## Known limits

Recorded as residual risks in section 12 of the model: log readers and retention are
not yet a recorded team decision; the application connects to its database as the
database owner; the demo runs over HTTP on localhost; container images are not pinned
by digest; there is no personal-data deletion feature; one person can still use several
verified identities for coupons (T27); and a charge whose order can never complete
needs manual reconciliation (T40). Product lists return at most 100 entries; the
payment and order lists are paginated. Passing tests are not a complete penetration
test.
