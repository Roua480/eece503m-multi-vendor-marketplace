# EECE 503M Multi-vendor Marketplace

Flask marketplace and payment gateway simulator by Joud, Zakaria, Roua,
Abd Rahman, Mhamad and Nour. Both services and the Buyer/Seller interfaces are
implemented. Submission readiness depends on validation of the final commit and
the remaining limitations recorded in the implementation status.
**Start with [implementation status](docs/STATUS.md) and [shared contracts](docs/CONTRACTS.md).**

## Start in one command

Install Git, Python 3.12+ and Docker Desktop with Linux containers/Compose. Start
Docker Desktop, clone this repository, open a terminal in its root, then run:

```sh
python scripts/dev.py
```

This generates local `.env` secrets if missing, builds both Flask services, starts
their separate PostgreSQL databases, applies both migration histories, adds demo
fixtures, and waits for readiness. It does not overwrite an existing `.env`.
Open **http://127.0.0.1:5000**. First image downloads can take several minutes.

Sellers can optionally choose a product photo while creating a draft, or add,
replace or remove it under **My products**. Without a photo, the existing
illustration remains. Supported files: still JPEG, PNG or WebP, up to 3 MiB,
4096 pixels per side and 8 megapixels. Removing a photo restores the illustration.
After updating this branch, rerun `python scripts/dev.py` to rebuild and apply
the product-image migration; images persist in the marketplace database.

```sh
python scripts/smoke.py
docker compose ps
docker compose logs -f
docker compose down
```

`down` stops the stack and retains database volumes. Do not delete `.env` while
keeping existing volumes: their stored database passwords must continue to match.
Use a separate throwaway Compose project/database for destructive experiments.
No gateway or database ports are published to the host.

## Read these before coding

| File | Purpose |
| --- | --- |
| [CONTRACTS.md](docs/CONTRACTS.md) | Architecture, data/transaction rules, internal Python interfaces |
| [openapi.yaml](docs/openapi.yaml) | Every planned endpoint, request, response, permission/action, owner and status |
| [authorization.yaml](config/authorization.yaml) | Runtime role grants and P1–P4 assignments |
| [OWNERSHIP.md](docs/OWNERSHIP.md) | Member assignments, coordinators, branches and suggested milestones |
| [STATUS.md](docs/STATUS.md) | What works now and what each owner must implement |
| [REVIEW_CHECKLIST.md](docs/REVIEW_CHECKLIST.md) | Fast self-review + separate AI review workflow |
| [ACCEPTANCE.md](docs/ACCEPTANCE.md) | Foundation checks and remaining feature acceptance tests |
| [SECURITY.md](docs/SECURITY.md) | Start here for the agreed v2 threat model and evidence rules |
| [Agreed threat model v2](docs/threat_model/Marketplace_Threat_Model_v2.pdf) | Shared security baseline; read sections 9, 11 and 12 before coding |
| [Team security actions](docs/threat_model/TEAM_ACTIONS.md) | Member responsibilities and feature PR evidence |
| [CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md) | Actual member contributions, separate from planned ownership |
| [VALIDATION.md](docs/VALIDATION.md) | Bootstrap test/review evidence and limitations |
| [AUTHORIZATION_AUDIT.md](docs/AUTHORIZATION_AUDIT.md) | Section 2 completion, audit helper handoff and repeatable demos |
| [AGENTS.md](AGENTS.md) | Shared instructions for every Codex/Claude coding session |

Original sources remain in the repository: `Project_2026.pdf`,
`EECE503M_Marketplace_Team_Plan_Updated.docx`, `Pre-Implementation_Agreements.docx`.
The PDF governs requirements; contract files specify shared implementation choices.

## Team ownership

| Member | Owner | Main area |
| --- | --- | --- |
| 1 | Joud | Accounts, Admin, Buyer checkout UI |
| 2 | Zakaria | Authorization, audit, CI/startup coordination |
| 3 | Roua | Catalog, Seller pages, shipping, inventory |
| 4 | Abd Rahman | Checkout and marketplace transaction/migration coordination |
| 5 | Mhamad | Finance, coupons and redemption |
| 6 | Nour | Gateway, payment integration, Buyer orders/delivery |

## Demo accounts and coupons

**Local coursework fixtures only.** All five initial accounts use
`DemoOnly-503M!2026`. Passwords are hashed in the database.

| Email | Roles / state |
| --- | --- |
| `buyer@demo.local` | Buyer |
| `seller@demo.local` | Buyer + verified Seller; Cedar Store |
| `unverified@demo.local` | Buyer + unverified Seller; Draft Store |
| `finance@demo.local` | Finance Officer |
| `admin@demo.local` | Admin; must replace default email AND password before operations |

Admin must replace both default credentials with `POST /api/admin/bootstrap` before
other operations. Registration is available at `/register`; signed-in Buyers use
`/checkout` for product selection and payment. Account settings, password changes,
phone verification, seller applications and sign-out are at `/account`. Sellers use
`/seller` for their products and `/seller/orders` for order details and shipping.
Unverified Sellers can create/edit drafts; publishing requires Admin verification.
Admin remains API-only. Buyers can check coupon eligibility and pay through the internal
gateway simulator from the checkout page.

| Coupon | Meaning |
| --- | --- |
| `WELCOME10` | 10% discount; 100 global uses |
| `FIXED500` | $5 fixed discount; 100 global uses |
| `EXPIRED10` | Expired 10% coupon |
| `LASTUSE` | $1 fixed discount; one global use |

Valid coupons start one day before first seed and expire 365 days after it. Every
buyer may use each coupon once. Buyers can check a code with `POST /api/coupons/preview`
(read-only, rate-limited); the Finance Officer creates coupons with
`POST /api/finance/coupons` and lists payments with `GET /api/finance/payments`.
The seed is repeatable: it inserts missing fixtures without resetting
passwords, stock, coupon counters or existing validity dates.

To add missing fixtures again:

```sh
docker compose exec marketplace flask --app marketplace seed
```

The gateway simulator accepts exactly `TEST-APPROVE` and `TEST-DECLINE`.
It persists and signs both outcomes. Checkout verifies the signature and the
request bindings before creating an order.

## API usage

Visit `/login` to sign in with a demo account, then `/api/docs` for a link to the
full OpenAPI file. Import `docs/openapi.yaml` into Swagger Editor/UI or Postman.
The application serves a simple docs page; an embedded Swagger UI is not included.
Endpoint specification does not imply implementation: inspect `x-status`.

For JSON login, retain cookies, get `/api/auth/csrf`, then send its token in
`X-CSRFToken` with `POST /api/auth/login`. After login fetch a fresh token before
mutating requests. A PowerShell example:

```powershell
$base = 'http://127.0.0.1:5000'
$csrf = Invoke-RestMethod "$base/api/auth/csrf" -SessionVariable demoSession
$body = @{ email = 'buyer@demo.local'; password = 'DemoOnly-503M!2026' } | ConvertTo-Json
Invoke-RestMethod "$base/api/auth/login" -Method Post -WebSession $demoSession -ContentType 'application/json' -Headers @{ 'X-CSRFToken' = $csrf.csrf_token } -Body $body
$csrf = Invoke-RestMethod "$base/api/auth/csrf" -WebSession $demoSession
Invoke-RestMethod "$base/api/auth/me" -WebSession $demoSession
```

Finance Officer example: log in as `finance@demo.local` the same way, fetch a fresh
token, then create a coupon (timestamps need an offset; they are stored in UTC) and
list payments:

```powershell
$coupon = @{ code = 'SPRING25'; type = 'percentage'; value = 25; valid_from = '2026-11-25T00:00:00Z'; valid_until = '2026-12-25T00:00:00Z'; max_uses = 50 } | ConvertTo-Json
Invoke-RestMethod "$base/api/finance/coupons" -Method Post -WebSession $demoSession -ContentType 'application/json' -Headers @{ 'X-CSRFToken' = $csrf.csrf_token } -Body $coupon
Invoke-RestMethod "$base/api/finance/payments" -WebSession $demoSession
```

Use that same session and fresh token for later mutations. The internal gateway
uses a distinct server-only bearer token; never copy it into browser code.

## Local development and tests

The applications run in containers; local Python tools provide fast editing checks.

```sh
python -m venv .venv
```

Activate `.venv` using `.venv\Scripts\Activate.ps1` on PowerShell or
`source .venv/bin/activate` on Linux/macOS. If activation is restricted, use the venv's
Python executable directly rather than changing machine-wide execution policy.

```sh
python -m pip install -r requirements-dev.txt
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m pytest -m "not postgres"
```

Fast tests use SQLite only for isolated policy/HTTP/constraint tests. They do not
prove PostgreSQL concurrency behavior. GitHub CI also migrates two real PostgreSQL
databases, checks for schema drift, exercises PostgreSQL constraints/login, and
tests migration downgrade/upgrade. Set `TEST_DATABASE_URL` and
`TEST_GATEWAY_DATABASE_URL` to **dedicated test databases**, migrate them, then run
`python -m pytest -m postgres` to run those checks locally. Do not point tests at
shared/demo databases.

Runtime dependencies are pinned in `requirements.txt`; test tools are pinned in
`requirements-dev.txt`. `.in` files describe direct dependency intent. Update pins
deliberately and run the full CI suite on Python 3.12 before merging.

## Migrations

Do not use `create_all()` at runtime. Marketplace and gateway have separate Alembic
histories and explicit database URLs. Startup applies migrations automatically.

**Checkout deployment rule (migrations 0004/0005, Abd Rahman).** Never run checkout
workers of different versions at the same time. Stop every running marketplace
worker, then migrate, then start the new version: the Compose flow `docker compose
down` → `python scripts/dev.py` already does this. Pre-0005 code resumes an expired
attempt without the fencing-token takeover, so it must not overlap 0005 workers. Never
delete `checkout_attempts` rows or clear `retired_at`: retirement tombstones guarantee
that a released key can never be charged. Downgrades are for empty test databases only.
With the development stack running, generate a revision directly into your checkout:

```sh
python scripts/migrate.py marketplace "Describe marketplace change"
python scripts/migrate.py gateway "Describe gateway change"
```

This helper bind-mounts your source into a one-off container so it reads your edited
models and saves the revision on your machine. Normal application containers use
built images; run `python scripts/dev.py` again after source changes to rebuild.
Review generated SQL and coordinate marketplace heads with Abd Rahman, gateway heads
with Nour. Never rewrite an already merged revision.

## Branches and self-merging

```sh
git switch main
git pull --ff-only
git switch -c your-name/feature
```

Commit and push small changes, open a PR, review the actual diff yourself and in a
separate Codex/Claude chat, fix findings, then self-merge when `quality`, `postgres`,
and `compose-smoke` pass. **No teammate approval is required.** Use the PR template
to record review/test evidence honestly. Contract changes update all affected callers
in the same PR or preserve compatibility, and affected owners must be notified.

An owner/admin can enforce PRs + required checks with zero required reviews. Write
access cannot enable repository protection; see REVIEW_CHECKLIST.md. Do not change
repository visibility or billing to enable it. Workflow files alone cannot enforce
branch rules.

## First integration target and delivery

First: seeded Buyer → Published product → approved no-coupon checkout → one Paid
order and a stock decrease. Then add decline, coupon, retries, concurrency,
shipping/delivery, and complete Buyer/Seller pages. Keep UI scope small.

Final submission: **December 1, 2026, 11:59 PM**. Deliver both services, Buyer/Seller
frontend, all-endpoint OpenAPI, security document with threat-to-code/test traceability,
and member contributions. Everyone must understand the whole system for the interview.


Account security: sessions expire absolutely after eight hours; logout signs out
all sessions for that account, including copied cookies. Password changes and
Admin bootstrap also revoke older sessions. Admin cannot suspend their own account.
Login has both IP and shared account limits, and credential changes are throttled.
See [account security review](docs/ACCOUNT_SECURITY_REVIEW.md) for threat mapping,
limits, verification and remaining deployment/integration work.
