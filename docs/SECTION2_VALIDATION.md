# Section 2 validation record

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
