# Seller UI independent diff review

November 27, 2026. Reviewer: Codex, in the user-requested review session of the
pre-existing uncommitted implementation on `codex/roua-seller-ui`. This session
reviewed the original work and then applied the authorized corrections. No
additional reviewer of those corrections or human visual review is claimed.

Reviewed the tracked diff and all seven new feature files against AGENTS.md,
README, Project_2026.pdf, CONTRACTS, OWNERSHIP, STATUS, OpenAPI, authorization YAML,
SECURITY, threat-model sections 9/11/12 and Roua's TEAM_ACTIONS row. Also inspected
the unchanged product/shipping handlers, policy engine, session loader and order
serializer. Original complete patch: `.local/seller-ui-review.patch`, SHA-256
`f5e1d28d7894c79387491e21fff0f9f6a9dda64de8384d9c819768fd200c93d6`.
The unrelated untracked `lecture slides/` directory was excluded from this work.

## Confirmed findings and fixes

1. **Medium: unrelated product edits restore stale stock or prices.**
   `marketplace/assets/seller.js:29` in the original patch (full product payload),
   now lines 33 and 44-53. Reproduce: load stock 3; a purchase commits stock 2;
   change only the product name and save. The original controller sends stock 3,
   which the existing absolute-stock PATCH correctly persists, replenishing a sold
   unit. An unchanged price can likewise overwrite another session's price edit.
   Suggested and applied fix: snapshot rendered values and send only changed fields
   through the existing partial PATCH; do not dispatch an unchanged edit. Explicit
   stock edits keep their agreed absolute-replacement semantics. No lock, endpoint,
   policy or transaction change is needed. T09/T19/T20.
   Regression tests `renaming a product does not overwrite stock or prices changed
   since page load` and `unchanged edits do not dispatch and deliberate stock edits
   remain absolute` fail against the original controller extracted from the patch
   (7 passed, 2 failed) and pass after correction. The real rendered-form HTTP test
   additionally commits a stock change after page load, then verifies that a
   name-only PATCH preserves it.

2. **Low: Seller-page 500 media types disagree with OpenAPI.**
   `docs/openapi.yaml:247` and `:289` in the original patch; corrected response
   definitions start at lines 247 and 296. Reproduce: a SQLAlchemy list load failure
   returns status 500 and `text/html` from `seller_pages.py`, while the documented
   Error reference allows only JSON. Suggested and applied fix: document both the
   safe HTML fallback and global JSON errors. The parametrized
   `test_page_load_failure_has_safe_reload_and_no_mutation_controls` now checks
   the actual response MIME type against each page's OpenAPI 500 definition.

## Security and ownership assessment

- Roua owns these pages, product controls and shipping controls. Central actions
  remain configurable; no new grants or copied endpoint permission matrix.
- Page SQL filters by the authenticated owner before sorting and the 100-row cap.
  Client owner/limit arguments do not expand access. Order output shows historical
  items/address/tracking without Buyer contact or payment credentials.
- P2 supplies create/edit/publish hints, with fresh authoritative locked checks in
  the unchanged product APIs. P1/P4 supplies shipping hints; actual shipping still
  permits only Paid to Shipped and rejects repetition/tracking replacement.
- Existing session DB/version/suspension/absolute-age checks and CSRF protection
  remain active. New page tests cover role removal, suspension and revocation;
  existing backend tests cover stale verification/ownership/session checks.
- Jinja escapes text, attributes and textarea content. Query values are not
  reflected by the new pages; hostile API errors use fixed textContent feedback.
  Stored product and historical order payloads have rendered escaping tests.
- USD parsing concatenates decimal digits into bounded safe integer cents. No
  floating-point dollar multiplication. Existing APIs reject booleans, fractions,
  negative values, overflow and client owner/status/verification fields.
- One mutation runs per page. Network/server/malformed success results disable
  submission and require reload/inspection, without an automatic creation retry.
  Only known validation/rate-limit rejections enable an in-page retry.
- Backend architecture, models, migrations, checkout helper signatures, payment
  verification and checkout-owned commits remain unchanged.

No remaining blocking defect was confirmed in this review. Read the executed
results in [ACCEPTANCE.md](ACCEPTANCE.md#seller-ui-independent-review-follow-up).
Controller tests use a DOM stub; HTTP tests exercise the actual Flask handlers.
They do not replace user visual checking or real-gateway W4 evidence. Lists remain
capped at 100; deliberate stock edits can still replace concurrently changed stock
under the explicit contract. T42 and T40 remain separate owner/integration work.
