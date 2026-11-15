# Self-review and independent AI review

Human teammate approval is not required. Passing checks and an honest review record
are required by the team's workflow. AI review assists the author; it is not proof.

## Before merging

- Pull/rebase or merge current main; resolve schema and interface conflicts.
- Run `python -m ruff check .`, `python -m ruff format --check .`, `python -m pytest`.
- Ensure GitHub `quality`, `postgres`, and `compose-smoke` checks pass for the current
  PR head. A run on an older commit is not evidence for the updated PR.
- Compare actual changes with the PDF, CONTRACTS.md, OpenAPI and policy configuration.
- Add feature tests, endpoint docs, relevant threat evidence and STATUS.md updates.
- Include migrations with model changes. Never use `create_all()` at application startup.
- Do not commit .env, secrets, local databases, logs, virtualenvs or personal tokens.
- Check backend permissions, trusted IDs, CSRF, money types, session suspension,
  request retries, state transitions and transaction boundaries as applicable.
- Read the diff yourself and be able to explain it in the professor's interview.

## Prompt for a separate Codex or Claude chat

Give the reviewer repository access or the complete changed files AND diff. A summary
alone is insufficient. Ask for review only, without editing, so fixes remain deliberate.

> Review this PR's actual diff against Project_2026.pdf, AGENTS.md,
> docs/CONTRACTS.md, docs/openapi.yaml, config/authorization.yaml and the unchanged
> callers. Find concrete correctness, authorization, money, concurrency, idempotency,
> CSRF, migration and integration problems introduced or left exposed by this change.
> Check that tests exercise behavior, not just mocks that reproduce the code. For each
> finding, give severity, file/line, a reproducible scenario, and a suggested fix.
> Distinguish blockers from suggestions and uncertainties. Do not approve based only
> on passing tests. Do not edit files or claim tests you did not run. State missing
> context. Confirm whether the documented contract and implementation agree.

Record reviewer/tool, date, findings, fixes, tests and remaining limitations in the PR.
Never claim an independent review if only the original authoring chat reviewed it.

## Repository settings

An owner/admin should protect `main` with PRs required, **zero required approving
reviews**, required status checks `quality`, `postgres`, `compose-smoke`, force-push
disabled and deletion disabled. Do not require CODEOWNERS reviews. Keep admin bypass
off if supported. The bootstrap PR can be self-merged without a teammate review.

Write access alone cannot apply these settings. The repository is private; branch
protection availability also depends on the account plan. If settings cannot be
enforced, record the limitation and follow the same workflow manually. Do not change
visibility or billing to work around it. GitHub itself controls self-merge permissions.
