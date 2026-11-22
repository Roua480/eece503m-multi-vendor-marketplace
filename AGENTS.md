# Instructions for every coding agent

Read `README.md`, `docs/CONTRACTS.md`, `docs/OWNERSHIP.md`, `docs/STATUS.md`,
`docs/openapi.yaml`, and `config/authorization.yaml` before editing. Consult
`Project_2026.pdf` for assignment requirements. The Word files are planning context;
the contracts make implementation choices. Do not silently change those choices.

Before implementing a feature, read `docs/SECURITY.md` and the agreed
`docs/threat_model/Marketplace_Threat_Model_v2.pdf`, especially sections 9, 11 and 12,
plus your row in `docs/threat_model/TEAM_ACTIONS.md`. The PDF replaces the earlier
shared threat model. Use its T01-T27 and T40-T42 IDs in PR evidence. Its snapshot
labels are not current test results; section 12C recommendations are optional and
section 12B proposals are not accepted decisions. Preserve assignment/contracts.

## Scope and team

Joud: accounts/Admin/Buyer checkout UI. Zakaria: policy/audit/startup.
Roua: catalog/Seller UI/stock. Abd Rahman: checkout/transaction and marketplace
migration coordination. Mhamad: Finance/coupons. Nour: gateway/Buyer orders.
Finish the assigned feature without replacing another owner's architecture.
No subagent or delegation requirement is imposed by this file.

## Non-negotiable boundaries

- Two Flask applications, two independent PostgreSQL databases and Alembic histories.
- Every marketplace route uses `@protected`; central policy evaluates RBAC before ABAC.
- Matrix and policy assignments are configuration, never duplicated in endpoints.
- Default deny, deny overrides, policy error denies. Never disable policy for a demo.
- Trusted attributes come from DB/session; never trust client role/owner/price/status.
- All money uses integer cents/Decimal; strict positive integer quantities, no booleans.
- Checkout alone owns marketplace commit; stock/coupon helpers never commit.
- Verify signed gateway response and all bindings before creating Paid.
- Idempotency is persisted and payload-bound; charge ID unique per order.
- Orders only Paid/Failed/Shipped/Delivered, exact permitted transitions.
- Never remove CSRF, suspension checks, rate limits, constraints or tests to make a flow pass.
- Never put secrets in source/logs/review output. `.env` is generated locally and ignored.
- Do not add OpenAI/provider integration: the application itself does not use AI.

## Changes and validation

Use a feature branch, small PR, self-review plus a separate AI diff review. No teammate
approval is required. Run `python -m ruff check .`, `python -m ruff format --check .`,
`python -m pytest`. Run relevant PostgreSQL/integration tests for transactions/migrations.
CI `quality`, `postgres`, `compose-smoke` must pass for the latest head before self-merge.
Independent review means a separate chat/reviewer with actual diff and contracts;
do not claim it occurred if it did not.

Model changes require a new Alembic revision, never edits to an already merged revision.
Coordinate marketplace revision heads with Abd Rahman; gateway with Nour. Changes to
shared interfaces update contract + implementation + callers + tests together. Notify
affected members; do not introduce a mandatory human approval step.

Update OpenAPI `x-status`, STATUS.md, acceptance evidence and threat traceability when
finishing a feature. Stubs return 501 and remain clearly labelled. Never claim that
foundation tests establish completed checkout/concurrency security.
