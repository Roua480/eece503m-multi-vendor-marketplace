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

## December 1 PR preparation and independent security review

Reviewed `codex/secure-product-images` against last-known `origin/main` 7be5fba,
including the image/transport commits and the Finance correction. GitHub fetch
could not authenticate, so current-main freshness and latest-head CI are not
verified. No PR publication or remote approval is implied by this local record.

Self-review covered the full source diff, the assignment/contracts/OpenAPI and
central policy, image decoding/MIME/pixel/metadata limits, P1/P2/session/CSRF,
rate/quota serialization, atomic persistence, migration compatibility, Seller
retry behavior, transport limits and Finance revocation/foreign-key lock ordering.
No actionable blocker was found. A bounded scan found none of five actual local
secret values in tracked files or new evidence; secret values were not printed.

Separate reviewer: Codex agent `independent_pr_security_review`, December 1, 2026,
in a separate review context with actual diff, source, contracts and unchanged
callers. Review was read-only. No actionable correctness/security blockers found.
The reviewer independently executed `tests/test_product_images.py` and
`tests/test_startup_limits.py`: **42 passed in 23.95 seconds**. It did not
independently rerun full Python, PostgreSQL or browser suites; those results remain
attributed to the authoring run and captured evidence. Review basis was HEAD
4bd5ab6 plus the working-tree Finance fix, whose source SHA-256 values match the
archive. Later changes for PR preparation are documentation/evidence only.

Fresh PR-preparation validation: Ruff lint/format and threat-model reference
validation pass; all **108 Node controller tests passed**. Earlier final-code
full validation: **1,395 backend + 133 PostgreSQL = 1,528 Python tests passed**,
both migration histories passed, and all four new Finance regressions failed
against the original implementation and passed with the correction. New Node
output is archived with the Finance evidence. This is 1,636 distinct automated
Python/Node cases; the independent focused 42 are a repeat subset.

Residual boundaries remain documented: native image decoder trust, per-Seller
rather than global storage limits, single-process rate-limit storage, local HTTP
settings and T40 manual reconciliation. These are not newly discovered blockers
or risks silently accepted by this review. No merge is authorized by this record;
latest-head quality/postgres/compose-smoke CI must pass before any future merge.

## December 1 authenticated main integration

After GitHub sign-in, fetched `origin/main` at 6c52fa7 (merged Finance PR #34).
Resolved overlap by preserving Mhamad's current Finance route exactly: `FOR SHARE`
actor lock, refreshed central session authorization, final denial and database-error
rollback. Retained both his tests and the four additional local lock-wait cases.
The earlier local `FOR NO KEY UPDATE` implementation and source hashes remain
historical evidence; they do not describe the integrated Finance route. The PR's
current scope is optional secure product images/transport hardening and the
updated model/evidence, plus supplemental Finance tests. Current-head CI and the
follow-up independent review determine integrated validation.

### Authenticated PR #36 and current-base re-review

GitHub sign-in succeeded using the repository-authorized account. Fetched current
main 6c52fa7, merged it and opened PR #36:
https://github.com/Roua480/eece503m-multi-vendor-marketplace/pull/36
The earlier authentication/freshness blocker above is resolved. The separate
reviewer re-inspected the combined source against that fetched base and found no
actionable code/security blockers. Finance route matches main exactly, preserving
PR #34's FOR SHARE/session/policy/error handling, and both regression sets remain.
Image runtime source is unchanged from the reviewer's independent 42 passing cases.
Historical Finance traceability is explicitly labelled as superseded; current
head CI quality/postgres/compose-smoke is required. No merge has been performed.

### PR #36 size-boundary fix review

The independent reviewer's Low exact-cap finding is resolved by the bounded
transport framing allowance in scripts/start.py. A fresh separate read-only review
of the actual fix found no new actionable security/correctness issue. The reviewer
checked pinned Waitress parser/task behavior, including decoded CONTENT_LENGTH
normalization for chunked requests; it did not rerun tests. Author execution:
87 focused cases passed, including 21 new boundary/framing cases. Current-head CI
supplies the full integration result. Payload caps, CSRF, policy and DB constraints
remain unchanged. No independent review or CI result from the earlier head is
presented as execution against this new code.
