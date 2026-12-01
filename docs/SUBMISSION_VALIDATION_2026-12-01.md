# Local submission validation - December 1, 2026

This is local evidence for the application source at
`b654cf266dbac2e15e9bafd30eb90bf9c4beb81d`, with documentation cleanup on
`docs/submission-status-validation`. It is not a remote CI result, a selected
submission commit, or a claim that all assignment requirements and risks are closed.

## Isolation and source

The normal Dockerfile and `python scripts/dev.py` were exercised from a copy of
tracked source. Compose project `submission-validation-20261201` used new named
volumes, generated secrets and host port 5508 instead of 5000. The port and project
name were the only Compose differences. Existing applications and demo databases
were not used. The test runner added the pinned development requirements to the
application image, used Python 3.12.13 and two separate PostgreSQL 17.12 test databases,
and mounted the tested source read-only.

All 140 tracked runtime/test/migration/configuration files in the tested copy
matched the working tree. Aggregate SHA-256 (sorted UTF-8 path, NUL, then binary
SHA-256 of file bytes for each file):
`d5806bedae9e5d0bc5a59501860a2ec48b8675933a187b3110e97e69c34e51a9`.
The manifest includes marketplace, gateway, shared, tests, migrations, config,
scripts, Dockerfile, alembic.ini and the runtime/development requirement locks.

## Results

- Canonical one-command build/startup: passed. Both services and both databases
  became healthy; both application migration histories were applied at startup.
- `scripts/smoke.py` with its base URL set to port 5508: passed readiness, catalog,
  CSRF, login, account page, policy denial, real-gateway Paid checkout and logout.
- `python -m pytest -q --tb=short`: 1,559 passed in 742.52 seconds, with
  no failures, errors or skips. Collection identifies 137 PostgreSQL tests and
  1,422 other tests. The PostgreSQL suite includes actual lock/race tests and
  real HTTP gateway integration, not just SQLite foundation checks.
- Both Alembic histories: upgrade to head and schema-drift checks passed.
  Disposable test-database downgrade/upgrade round trips passed for both
  marketplace and gateway; the full runner exited successfully.
- `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs
  tests/seller_ui.test.cjs tests/souq_theme.test.cjs`: 108 passed, no skips/failures.
- The existing image browser rehearsal, adapted only for the local Playwright
  path, port and output folder: 15/15 passed in Windows Edge. Seller draft/image
  creation, replacement, removal, publication, public catalog and Buyer checkout
  image rendering were exercised. Catalog/Seller screenshots were inspected.
- The archived lifecycle rehearsal, adapted only for port 5508: 33/33 passed.
  Includes a dedicated last-stock race, order ownership, shipping/delivery,
  skipped/repeated transitions, Admin credential bootstrap, suspension/session
  revocation, T42 hidden listings and stale-cart rejection, retirement proof,
  reactivation and a fresh approved checkout with a coupon.
- `python -m ruff check .`, `python -m ruff format --check .`, dependency
  consistency and `python scripts/validate_threat_model.py`: passed. The model
  validator checked 31 threats, 124 test references and 51 operations.

## Checkout script exception and independent boundary check

`scripts/attack_checkout.py` ran against the isolated real services with CSRF and
normal rate limits enabled. It reported 26/27 checks passing. Its only failed
assertion assumes that no unrelated process listens on host port 5001. This
machine already runs another application's nginx on that port. The assertion
therefore does not identify the marketplace gateway.

Direct `docker inspect` of this run's gateway and both database containers returned
empty `HostConfig.PortBindings` for each. The unrelated application was untouched.
The 26 passing assertions include tampering rejection, server discounts, replay
binding, coupon reuse rejection, last-unit and same-key races, stock invariants,
Finance payment visibility/minimization, CSRF and login/checkout rate limits.
Do not describe the unmodified script as 27/27 passing.

## Audit and threat traceability

Collected marketplace logs contained 396 authorization events, 11 successful and
5 failed logins, 7 payment events, 9 order-state events, 2 coupon redemptions,
3 product creations, 4 product updates, 2 publications, 4 Admin operations and
1 session-revocation event. Neither generated environment secrets nor the demo
password appeared in the collected output. These are aggregate observations,
not a per-request audit-completeness or tamper-resistance proof.

The checkout/gateway/race checks support T08-T12, T18-T21 and T40; policy,
ownership, workflow and Admin/session checks support T01-T07, T13, T15-T17,
T25-T26 and T41-T42. Image rehearsal supports T43. Full automated test names and
their boundaries remain in the existing threat model and acceptance evidence.
This record adds execution evidence without changing threat ratings or accepting
Section 12B proposals.

## Review and remaining limitations

Self-review and a separate AI reviewer examined the actual README/STATUS/SECURITY
diff against the contracts, authorization configuration, OpenAPI and merge history.
The final independent review also checked this evidence record and the acceptance
link against the local logs, JUnit results and source/audit summaries.
The reviewer found a remaining present-tense local-image claim; it was corrected,
and re-review found no actionable issues. This is review of documentation, not a
new independent security audit of the application.

The 100-entry list caps without pagination, T40 manual reconciliation and open
Section 12B access/retention/deployment decisions remain. Remote `quality`,
`postgres` and `compose-smoke` checks still need to pass on the eventual PR/head,
and the team must select and validate its final submission commit.

Cleanup completed: only the validation project's four service containers,
network and two volumes were removed. The `--rm` test runner was also removed;
pre-existing applications and volumes were retained.
Detailed local logs, JUnit output and browser screenshots are under the ignored
`.local/submission-validation/` directory; generated secrets are not submission
evidence and must not be committed.
