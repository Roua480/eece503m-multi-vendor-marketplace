# Team ownership

| Member | Owner | Implementation scope | First feature PR |
| --- | --- | --- | --- |
| 1 | Joud | Registration, password change, seller application, Admin bootstrap/verification/suspension/reactivation, session invalidation, demo account seed, Buyer checkout UI | Finish register/password/bootstrap using existing session foundation |
| 2 | Zakaria | Central RBAC/ABAC P1–P4, configurable rules, audit infrastructure, authorization tests, startup and initial repository coordination | Extend policy tests with teammates' real routes; maintain fail-closed integration |
| 3 | Roua | Catalog/search, Seller pages, own products/drafts/publication, seller orders/shipping, stock operations | Replace product-create/update/publish stubs and add Seller UI |
| 4 | Abd Rahman | Checkout validation/totals, single-seller rules, orders Paid/Failed, transaction coordination, checkout integration tests | Implement no-coupon checkout against an injected gateway adapter |
| 5 | Mhamad | Finance coupon API, coupon quote/preview/redemption, usage constraints, payment list, coupon concurrency tests | Implement quote service and coupon creation using shared schema |
| 6 | Nour | Gateway/database, request authentication, signed results, verification integration, idempotency, Buyer order history/delivery | Replace charge stub; test approval/decline/retry before buyer order pages |

## Shared code coordination

User-authorized extension on December 1: Joud implements optional product images
on `codex/secure-product-images`, touching shared product/Seller presentation
owned by Roua, central P2/action configuration owned by Zakaria and marketplace
migration head coordination owned by Abd Rahman. Existing component ownership
above is unchanged. The contract, migration, policy matrix, tests and security
model change together; this note is the repository handoff, not a claim that an
external teammate notification or approval occurred.

- Zakaria coordinates skeleton, startup, authorization configuration, audit helper and CI.
- Abd Rahman coordinates marketplace migrations and transaction boundaries. Other members
  write their own migrations, check current head and resolve conflicts before merging.
- Nour coordinates gateway schema and migrations. Never merge its history with marketplace.
- Each endpoint owner documents it, tests it, emits feature events, contributes threats,
  and updates STATUS.md. Zakaria does not write everyone's tests or logging calls.
- Joud owns CSRF/session behavior for account flows; other owners preserve global CSRF.
- Joud owns login rate limits; Mhamad preview limits; Abd Rahman checkout limits.
- Each member contributes to SECURITY.md. Zakaria coordinates final assembly; everyone
  can be interviewed on any subsystem.

## Branches

Use feature branches such as `joud/accounts`, `zakaria/authorization`, `roua/catalog`,
`abd-rahman/checkout`, `mhamad/coupons`, `nour/gateway`. Prefer short-lived sub-branches
for individual PRs. Codex-created branches default to `codex/<feature>`.
No required teammate approval: author tests, requests an independent AI diff review,
fixes findings, then self-merges after CI passes. Notify impacted owners about shared
contract changes and update all callers in the same PR or maintain compatibility.

## Suggested milestones

Dates use the team's Beirut calendar and are planning targets, not assignment changes.

- November 17: everyone runs foundation; first small feature PRs connect to contracts.
- November 20: login → published product → approved no-coupon checkout on real gateway.
- November 23: declines, coupons, buyer/seller pages, shipping and delivery integrated.
- November 26: retry/concurrency/authorization attacks and missing-controls review.
- November 29: clean-clone rehearsal, OpenAPI/threat traceability and interviews.
- December 1: final checks and submit before 11:59 PM; avoid last-minute feature work.
