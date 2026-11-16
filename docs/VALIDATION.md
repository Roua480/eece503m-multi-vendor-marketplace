# Starter validation and independent review

Reviewed November 16, 2026 (Beirut). This record covers the bootstrap foundation,
not future feature implementations. Live GitHub CI is the authority for the latest head.
Later Section 2 work has a separate [validation record](SECTION2_VALIDATION.md).

## Independent AI review

The lead explicitly requested a separate review agent. It reviewed the actual
source, tests, assignment/contract requirements, models/migrations, startup and CI
without editing files. It independently ran 50 policy/payment/OpenAPI/route tests
and 31 updated HTTP tests successfully. It found no remaining release-blocking
defect within the explicitly documented starter scope.

Finding fixed: silent JSON parsing and a broad context exception handler converted
malformed/oversized checkout input into authorization 403. The fix preserves safe
400/413/415 responses, maps explicit input validation to 422, logs rejection, and
continues to deny unexpected context/policy failures. New regressions cover these
cases, boolean quantities and duplicate product IDs.

Integration note applied: authentication/context reads start an implicit SQLAlchemy
transaction. CONTRACTS.md now defines adoption of that request transaction and fresh
locked reads before policy/state rechecks, avoiding a nested `session.begin()` error.

The author also fixed and regression-tested stable seed identity so restarting after
the Admin changes default email does not recreate a new default Admin account.

## Executed foundation checks

- Local lint and format checks; dependency consistency (`pip check`).
- Full foundation tests on Windows Python 3.14 and GitHub Linux Python 3.12.
- Valid OpenAPI and exact route/action/owner coverage for both services.
- Actual Docker build and one-command startup; all four services healthy.
- Actual HTTP smoke: readiness, Published catalog, CSRF, login, role denial,
  honest checkout 501 stub, authenticated contract download, logout.
- Actual PostgreSQL migration/schema drift checks for both histories.
- GitHub PostgreSQL tests: separate schemas, repeatable seed/login, constraints,
  and downgrade/upgrade of both migration histories.
- Staged-file scan against generated local secrets: no generated secret committed.

CI uses three jobs: `quality`, `postgres`, `compose-smoke`. All passed on the initial
bootstrap commit; final fixes must also pass before merging. Consult the PR checks
for current results rather than treating this historical record as a permanent pass.

## Limits

Checkout, coupon redemption, gateway charge persistence, full Buyer/Seller flows,
business concurrency tests and final security traceability remain assigned work.
Passing foundation tests does not prove those unfinished features are secure.
The independent reviewer did not rerun Docker/PostgreSQL itself; those checks were
run by the authoring agent and CI. Repository WRITE access cannot enforce branch
protection; an owner/admin must apply the documented PR/check rules if supported.
