# Section 2 validation record

## November 23 merged-feature follow-up

Baseline `65708e6`. See [integration evidence](SECTION2_INTEGRATION.md) for the
current v2 threat mapping, exact scope and owner follow-ups. The November 16 record
below is historical and remains explicit about its sentinel/foundation limits.

Executed on Windows Python 3.12:

- Before the correction, nine new configuration/audit/loader regression cases
  failed, reproducing the ambiguity, missing denial audit and exception-text exposure.
- After correction, 17 new focused non-PostgreSQL cases passed; five OpenAPI/route
  contract tests passed. An earlier policy/route/hardening check passed 63 cases.
- Ruff lint and format checks passed; all 36 Node controller
  tests passed with the merged account/checkout UI unchanged.
- A new isolated PostgreSQL 17 container hosted two dedicated test databases.
  Both Alembic histories upgraded and both schema-drift checks passed.
  `python -m pytest -m postgres -q`: **64 passed, 1090 deselected**. This includes
  all four new real Seller lock-wait expiry/control cases and the existing owner
  race suites. The container and generated local test credentials were removed.

PostgreSQL execution is not evidence of a completed real gateway: checkout's
payment adapter is still fake where labelled. Log access/retention was explicitly
left open for the group by the user. No section 12B proposal is marked accepted.

### Separate November 23 diff review

A separate read-only AI reviewer inspected candidate `1fde5d5` against `65708e6`,
the real callers, contracts, agreed v2 model and new test fixtures. It independently
ran all 17 new focused non-PostgreSQL cases successfully and checked duplicate merge
overrides/unhashable YAML keys. It confirmed RBAC-before-ABAC, signed-actor binding,
session validation reuse, transaction ownership and safe audit fallback.

The review corrected overbroad live-attack mapping: Buyer IDOR/delivery are not
claimed by the new workflow, shipping is labelled partial workflow evidence, and
the fake-gateway limit is explicit. The workflow also now exercises both exact
wrong-role requests from section 11 row 16. The reviewer rechecked these corrections
and found no release-blocking issue in scope. It did not independently run Docker
or PostgreSQL; the isolated run above and CI supply that execution evidence.

After review, the duplicate-version test input was strengthened to use a valid
action and conflicting versions (2 then 1); all 12 hardening cases passed again.
Production code is unchanged from the reviewed candidate.

Required latest-head GitHub checks remain `quality`, `postgres`, `compose-smoke`.

## November 16 original foundation validation

November 16, 2026, Beirut. Scope: independent authorization/audit work, not completed
marketplace business features. The latest PR/main CI checks establish current status.

## Independent review

A separate read-only review agent inspected the actual diff, current callers,
contracts, tests, PostgreSQL fixtures and handoff documentation. It independently
ran 286 audit/matrix/route tests, then 255 audit/matrix tests after the configuration
fix; all passed. It reported no remaining release-blocking issue in this scope.

The review found that mixed-case action names could pass configuration validation
but fail audit validation. Startup now uses the same lowercase action regex as the
logger, and a regression test rejects mixed-case names. The reviewer verified the fix.
The shipping handoff fragment was also changed to include a real denial return.

Production code changes are restricted to `marketplace/policy.py` and
`marketplace/audit.py`. Models, migrations, gateway code, account/business handlers,
HTTP endpoints, permission grants and stub statuses remain unchanged. Documentation
and new isolated tests explain the additive audit helper interface.

## Executed and repeatable checks

```sh
python -m ruff check .
python -m ruff format --check .
python -m pytest
python -m pytest -m "not postgres" --cov=marketplace --cov=gateway --cov=shared --cov-report=term-missing
```

The full local standard suite passed on Windows Python 3.14. The full suite with
coverage passed on the project's Python 3.12 runtime. A separate optional coverage
run on Windows 3.14 failed inside SQLAlchemy's Cython cache traversal with
`TypeError: 'InternalTraversal' object is not callable`; the ordinary 3.14 run and
3.12 coverage run passed. No application checks or dependency pins were disabled to
hide that result. Use Python 3.12 for the reproducible Docker/CI/development baseline.

Local PostgreSQL tests skip unless explicit dedicated migrated test URLs are set.
CI `postgres` runs the original migration/schema checks plus both new fresh-state
policy rechecks against PostgreSQL. CI `compose-smoke` builds/starts both services
and exercises real HTTP/login/permission behavior. CI `quality` validates OpenAPI,
route coverage, lint/format and the complete non-PostgreSQL suite on Linux Python 3.12.
All three must pass for the latest head before self-merge.

## Evidence boundaries

- The expected permission matrix is independent of runtime YAML values.
- Route authorization tests keep real metadata/loaders but use test-only 204 handlers;
  they prove gating, not real product/order/payment writes.
- PostgreSQL recheck tests use independent writer connections and refresh/lock reads;
  they do not assert last-unit stock, coupon or gateway idempotency guarantees.
- Audit helper tests cover required fields, value limits, safe errors, request/UTC
  correlation, current caller compatibility, and rejection before sink output.
- The independent reviewer did not run Docker/PostgreSQL itself. CI provides that
  execution evidence. Owner feature integration and final demos remain in the handoff.
