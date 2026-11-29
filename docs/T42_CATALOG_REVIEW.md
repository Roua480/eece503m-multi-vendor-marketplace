# T42 catalog-only handoff

November 29, 2026. Branch: `codex/roua-t42-catalog`; base main `b6e5606`.
Abd Rahman's checkout is already merged in PR #29, including his review fixes.
Only `marketplace/routes.py` and new visibility tests change application/test code.
The old integration branch and all three commits remain intact; nothing from the
old checkout patch is to be pushed. No push or merge is authorized in this chat.

The visibility implementation is byte-identical to `c532fa5:marketplace/routes.py`.
The previous separate Codex review found no actionable findings on November 28,
with the actual diff and contracts, on the older integration base. That historical
review is not a new independent review of this split: updated main, the new cap
regression and documentation have self-review only. No additional reviewer was
spawned or invented. Exact current checks and limits are in ACCEPTANCE.md.

For an independent diff review, inspect `git diff b6e5606` plus the new untracked
files (or the final commits), AGENTS.md, contracts/OpenAPI/configuration, SECURITY,
PDF sections 9/11/12 and team actions. Check SQL filtering before the cap, current
DB reads, P1 Draft/owner/Admin behavior, reactivation, suspension/session denial,
unchanged paid replay/same-key recovery, and integration with #29. Verify no
checkout implementation/test or migration is included. Distinguish SQLite/fake
payment results, real PostgreSQL checks and a future combined browser rehearsal.

Self-review: current Seller state comes from the DB scalar/join; no client Seller
state is trusted; direct access still passes central P1; the normal account guard
blocks suspended sessions. All public list paths reuse the filtered query. Admin
retains only existing Published access. P3 and checkout ownership/locks are intact.
The new cap case places 101 hidden products before a later eligible product and
checks HTML/JSON search/catalog plus selection. No new route, policy or permission.


Final local results: full host suite 1347 passed/123 PostgreSQL skips (499.20 s),
separate PostgreSQL suite 123 passed/1347 deselected/no skips (66.15 s), both
migration histories/dependency checks passed; Ruff/format/diff checks passed and
102 JavaScript cases passed. See ACCEPTANCE.md for exact commands and limits.
Only documentation changed after the full test run. No new independent review,
remote CI or combined browser rehearsal is claimed. The review bundle including
new files and the PR description are saved under `.local/t42-catalog-*20261129*`.
