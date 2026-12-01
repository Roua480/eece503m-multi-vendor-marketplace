# Souq — EECE 503M Multi-vendor Marketplace

A Flask marketplace where independent Sellers list products and Buyers pay with
simulated cards and platform coupons, plus a separate payment gateway simulator.
Built by Joud, Zakaria, Roua, Abd Rahman, Mhamad and Nour for EECE 503M (Software
Security). Each service has its own PostgreSQL database, and every request passes one
central RBAC + ABAC policy module.

**Contents:** [Start](#start-in-one-command) ·
[Accounts](#demo-accounts-and-passwords) · [Products and coupons](#sample-products-coupons-and-test-cards) ·
[Web interface](#buyer-and-seller-web-interface) · [API](#api-documentation-and-usage) ·
[Tests](#tests) · [Documentation](#documentation-map) · [Team](#team-and-contributions)

## Start in one command

You need Git, Python 3.12+ and Docker Desktop (Linux containers with Compose). Start
Docker, clone this repository, open a terminal in its root and run:

```sh
python scripts/dev.py
```

Then open **http://127.0.0.1:5000**. The first run downloads images and can take
several minutes. The command:

1. creates a local `.env` with random secrets if none exists (it never overwrites one);
2. builds both services and starts them with their two separate PostgreSQL databases;
3. applies both migration histories;
4. adds the demo accounts, products and coupons listed below;
5. waits until both services report ready.

Useful commands afterwards:

```sh
python scripts/smoke.py     # end-to-end check; places one Paid order as the demo Buyer
docker compose ps           # service status
docker compose logs -f      # live logs, including the JSON audit log
docker compose down         # stop; database volumes are kept
```

The smoke check buys one unit of a seeded product, and the seed never resets stock or
coupon counters. To return to the exact seeded state shown below, remove the volumes and
start again: `docker compose down -v`, then `python scripts/dev.py`.

Only the marketplace is published, on `127.0.0.1:5000`. The gateway and both databases
have no host ports. Keep `.env` for as long as you keep the database volumes: the
stored database passwords must continue to match. After pulling new code, run
`python scripts/dev.py` again to rebuild and apply new migrations.

## Demo accounts and passwords

Local coursework fixtures only. **Every seeded account uses the password
`DemoOnly-503M!2026`.** Passwords are stored hashed.

| Email | Password | Role and state | Use it to |
| --- | --- | --- | --- |
| `buyer@demo.local` | `DemoOnly-503M!2026` | Buyer | Browse, check coupons, pay, track orders, confirm delivery |
| `seller@demo.local` | `DemoOnly-503M!2026` | Buyer + **verified** Seller (Cedar Store) | Create, edit and publish products; ship orders. Own products are not offered at checkout, and an API attempt to buy one is refused by P3 with 403 |
| `unverified@demo.local` | `DemoOnly-503M!2026` | Buyer + **unverified** Seller (Draft Store) | Create and edit Drafts; publishing is refused by P2 until an Admin verifies |
| `finance@demo.local` | `DemoOnly-503M!2026` | Finance Officer (API only) | Create coupons, list all payments |
| `admin@demo.local` | `DemoOnly-503M!2026` | Admin (API only), default credentials | Must first replace **both** email and password (until then every other page and endpoint answers 403), then verify Sellers and suspend or reactivate accounts |

Finance Officer accounts come only from the seed; they cannot self-register. New
visitors register as Buyers at `/register` (passwords are 12–128 characters).
The seed is repeatable: `docker compose exec marketplace flask --app marketplace seed`
adds missing fixtures without resetting passwords, stock, coupon counters or dates,
and it never recreates the default Admin after its email was changed.

## Sample products, coupons and test cards

| Product | Seller | Price | Stock | Status |
| --- | --- | --- | --- | --- |
| Demo Notebook | Cedar Store (`seller@demo.local`) | $20.00 | 10 | Published |
| Last Unit | Cedar Store (`seller@demo.local`) | $35.00 | 1 | Published; use it for the last-item race |
| Private Draft | Draft Store (`unverified@demo.local`) | $15.00 | 5 | Draft; visible only to its Seller |

| Coupon code | Discount | Global uses | State |
| --- | --- | --- | --- |
| `WELCOME10` | 10% (rounded half up to the cent) | 100 | Valid |
| `FIXED500` | $5.00 fixed | 100 | Valid |
| `LASTUSE` | $1.00 fixed | **1** | Valid, single use |
| `EXPIRED10` | 10% | 10 | **Expired** |

Valid coupons start one day before the first seed and end 365 days after it. Each
Buyer can use a coupon once, one coupon per order, and a discount never exceeds the
order subtotal. Codes are case-insensitive.

| Test card label | Gateway result | Order |
| --- | --- | --- |
| `TEST-APPROVE` | Approved | Created as **Paid**; stock and coupon use are recorded |
| `TEST-DECLINE` | Declined | Recorded as **Failed**; stock and coupon are unchanged |

The gateway accepts exactly these two labels, stores both outcomes and signs every
response. Checkout creates an order only after verifying the signature and that the
amount, currency, key and request hash match what the server computed.

## Buyer and Seller web interface

Sign in at `/login`. Buyer and Seller features have pages; Finance Officer and Admin
features are API-only, as the assignment specifies.

| Page | Who | What you can do |
| --- | --- | --- |
| `/` | Everyone | Browse and search Published products |
| `/register`, `/login` | Visitors | Create a Buyer account, sign in |
| `/checkout` | Buyer | Choose products and quantities from one Seller, enter a shipping address, check a coupon and see the discounted total, pick a test card and pay |
| `/orders` | Buyer | Order history with items, totals and tracking; confirm delivery of a Shipped order |
| `/account` | Buyer | Change password, apply to become a Seller, optional phone verification, sign out of all sessions |
| `/seller` | Seller | Own Draft and Published products: create a Draft, edit, publish (verified Sellers), add or remove a product photo |
| `/seller/orders` | Seller | Orders for own products with the shipping address; mark a Paid order Shipped with a tracking number |
| `/api/docs` | Signed-in users | Link to the OpenAPI specification |

A five-minute tour:

1. As `buyer@demo.local`, open `/checkout`, set Demo Notebook to quantity 2, enter an
   address, type `WELCOME10` and press **Check coupon and total** ($40.00 − $4.00 =
   $36.00). Pay with `TEST-APPROVE`: the order is **Paid**.
2. Start another order and pay with `TEST-DECLINE`: the order is **Failed** and stock is
   unchanged. Try `EXPIRED10`: it is refused before any payment.
3. As `seller@demo.local`, open `/seller/orders`, enter a tracking number on the Paid
   order and press **Mark shipped**. On `/seller`, create a Draft, edit it and publish it.
4. Back as the Buyer, open `/orders`, expand **Order details** on the Shipped order and
   press **Confirm delivery**: it becomes **Delivered**.
5. As `unverified@demo.local`, open `/seller`: the Draft can be edited but there is no
   publish action until an Admin verifies the Seller (see the API section).

Product photos are optional: still JPEG, PNG or WebP up to 3 MiB, 4096 pixels per side
and 8 megapixels. Without a photo the built-in illustration is shown.

## API documentation and usage

**[docs/openapi.yaml](docs/openapi.yaml) documents every endpoint of both services**:
request bodies, responses, the authorization action (its role grants are in
`config/authorization.yaml`), the ABAC policies and the owner of each operation. A contract test fails if a runtime route is missing from the file or the
file lists a route that does not exist. Import the file into Swagger Editor, Swagger UI
or Postman, or download it from the running application at `/api/openapi.yaml`
(signed in). The application itself does not embed Swagger UI.

Every request that changes data needs the session cookie **and** a CSRF token:

1. `GET /api/auth/csrf` with a cookie jar;
2. `POST /api/auth/login` with that token in `X-CSRFToken`;
3. `GET /api/auth/csrf` again (login starts a new session) and send the new token on
   each `POST`, `PUT`, `PATCH` or `DELETE`.

### Finance Officer and Admin with curl (bash)

```sh
BASE=http://127.0.0.1:5000
csrf()  { curl -s -b "$1" -c "$1" "$BASE/api/auth/csrf" | python -c "import json,sys; print(json.load(sys.stdin)['csrf_token'])"; }
login() { curl -s -b "$1" -c "$1" -H "X-CSRFToken: $(csrf "$1")" -H "Content-Type: application/json" \
          -d "{\"email\":\"$2\",\"password\":\"$3\"}" "$BASE/api/auth/login"; echo; }
post()  { curl -s -b "$1" -c "$1" -H "X-CSRFToken: $(csrf "$1")" -H "Content-Type: application/json" \
          -d "$3" "$BASE$2"; echo; }

# Finance Officer: create a coupon, then list all payments
login finance.txt finance@demo.local 'DemoOnly-503M!2026'
post  finance.txt /api/finance/coupons '{"code":"SPRING25","type":"percentage","value":25,"valid_from":"2026-12-01T00:00:00Z","valid_until":"2027-01-01T00:00:00Z","max_uses":50}'
curl -s -b finance.txt "$BASE/api/finance/payments"; echo
# More than 100 payments: send the previous page's next_after as after
# curl -s -b finance.txt "$BASE/api/finance/payments?after=<next_after>"; echo

# Admin: replace BOTH default credentials first; everything else is refused until then
login admin.txt admin@demo.local 'DemoOnly-503M!2026'
post  admin.txt /api/admin/bootstrap '{"current_password":"DemoOnly-503M!2026","new_email":"admin@example.test","new_password":"Choose-A-New-Pass!2026"}'

# Admin: verify, suspend and reactivate. USER_ID is the "id" that the target account
# sees in GET /api/auth/me (the checkout page also shows each product's Seller ID).
post  admin.txt /api/admin/sellers/$USER_ID/verify '{}'
post  admin.txt /api/admin/accounts/$USER_ID/suspend '{}'      # their sessions stop at once
post  admin.txt /api/admin/accounts/$USER_ID/reactivate '{}'
```

Separation of duties is enforced by the permission matrix: the Admin receives 403 on
the Finance endpoints, and the Finance Officer receives 403 on the Admin endpoints.

### PowerShell

```powershell
$base = 'http://127.0.0.1:5000'
$csrf = Invoke-RestMethod "$base/api/auth/csrf" -SessionVariable demoSession
$body = @{ email = 'finance@demo.local'; password = 'DemoOnly-503M!2026' } | ConvertTo-Json
Invoke-RestMethod "$base/api/auth/login" -Method Post -WebSession $demoSession -ContentType 'application/json' -Headers @{ 'X-CSRFToken' = $csrf.csrf_token } -Body $body
$csrf = Invoke-RestMethod "$base/api/auth/csrf" -WebSession $demoSession
$coupon = @{ code = 'SPRING25'; type = 'percentage'; value = 25; valid_from = '2026-12-01T00:00:00Z'; valid_until = '2027-01-01T00:00:00Z'; max_uses = 50 } | ConvertTo-Json
Invoke-RestMethod "$base/api/finance/coupons" -Method Post -WebSession $demoSession -ContentType 'application/json' -Headers @{ 'X-CSRFToken' = $csrf.csrf_token } -Body $coupon
Invoke-RestMethod "$base/api/finance/payments" -WebSession $demoSession
```

Coupon timestamps need an explicit offset (`Z` or `+02:00`) and are stored in UTC. The
gateway uses a separate server-only bearer token that never reaches the browser.

## How it is built

- **Two services, two databases.** The marketplace owns users, products, coupons,
  orders and payments; the gateway owns only charges. Neither reads the other's
  database, and each has its own Alembic migration history.
- **Central authorization.** Every route is checked by `marketplace/policy.py`: RBAC
  first, then the ABAC policies P1 ownership, P2 Seller verification, P3 no self-dealing
  and P4 order state. The permission matrix and the policy assignments live in
  [config/authorization.yaml](config/authorization.yaml), not in the handlers. Unknown
  routes and policy errors are denied, and every decision is logged with its policy.
- **Checkout integrity.** Prices, discounts and totals are computed on the server in
  integer cents. Stock and coupon use change only for an approved payment, in one
  transaction under row locks, and checkout requests carry an idempotency key.
- **Sessions.** Roles, verification and suspension are read from the database on every
  request. Sessions end after eight hours; logout, password change and suspension revoke
  existing sessions immediately. All mutations require CSRF, and login, coupon checks
  and checkout are rate-limited.
- **Audit log.** JSON lines on the marketplace's standard output
  (`docker compose logs marketplace`): logins, authorization decisions, payments, order
  state changes and Admin operations, with no passwords, tokens or addresses.

Known limits are recorded in [docs/STATUS.md](docs/STATUS.md) and the threat model: product
lists return at most 100 entries (the Finance payment list and Buyer and Seller order
history are paginated, 100 per page, with `?after=`), a charge whose order can never complete needs
manual reconciliation, the demo runs over HTTP on localhost, and some operational
decisions (log access and retention) are still open.

## Tests

```sh
python -m venv .venv            # then activate it
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m ruff format --check .
python -m pytest -m "not postgres"
node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs tests/souq_theme.test.cjs
```

The fast suite uses SQLite and covers policy, HTTP, input and page behaviour. The
concurrency evidence (last item, last coupon use, retries, lock waits) needs real
PostgreSQL: set `TEST_DATABASE_URL` and `TEST_GATEWAY_DATABASE_URL` to **dedicated,
migrated test databases** and run `python -m pytest -m postgres`. Never point tests at
the demo databases. GitHub CI runs lint, both suites, migration checks and a Compose
smoke test (`quality`, `postgres`, `compose-smoke`). `scripts/attack_checkout.py` runs
the business-logic attacks against a running stack; run it only on a fresh stack
(`docker compose down -v`, then `python scripts/dev.py`), because it uses up demo stock
and coupons and waits for rate-limit windows. The latest full local run is
recorded in [docs/SUBMISSION_VALIDATION_2026-12-01.md](docs/SUBMISSION_VALIDATION_2026-12-01.md).

## Documentation map

| File | Purpose |
| --- | --- |
| [docs/openapi.yaml](docs/openapi.yaml) | Every endpoint: request, response, action, policies, owner |
| [Threat model v2 (PDF)](docs/threat_model/Marketplace_Threat_Model_v2.pdf) | The security document: threats, controls and traceability to code and tests |
| [docs/SECURITY.md](docs/SECURITY.md) | Entry point to the threat model and its evidence rules |
| [docs/CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md) | What each of the six members built |
| [docs/STATUS.md](docs/STATUS.md) | What is implemented and the remaining limitations |
| [docs/CONTRACTS.md](docs/CONTRACTS.md) | Architecture, transaction rules and internal interfaces |
| [config/authorization.yaml](config/authorization.yaml) | Role grants and P1–P4 assignments used at runtime |
| [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) | Test evidence per feature and threat |
| [docs/OWNERSHIP.md](docs/OWNERSHIP.md), [docs/REVIEW_CHECKLIST.md](docs/REVIEW_CHECKLIST.md), [AGENTS.md](AGENTS.md) | Planned ownership and the team's review workflow |

The assignment is `Project_2026.pdf`; the two Word files are the team's planning
documents. The PDF governs requirements and the contract files record the team's
implementation choices.

## Team and contributions

| Member | Main area |
| --- | --- |
| Joud | Accounts, sessions, Admin operations, Buyer checkout and account pages, product images |
| Zakaria | Project starter, central authorization, audit logging, startup, CI and integration |
| Roua | Seller products and pages, shipping, inventory, storefront design, catalog visibility |
| Abd Rahman | Checkout transaction, idempotency and recovery, marketplace migrations |
| Mhamad | Coupons, Finance APIs, coupon preview |
| Nour | Payment gateway charge handling and verified client, Buyer orders and delivery |

**[docs/CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md) describes each member's contribution in
detail**, with the code, tests and merged pull requests behind it.

## Development notes

### Migrations

The applications never call `create_all()`; startup applies Alembic
migrations. With the stack running, generate a revision into your checkout with
`python scripts/migrate.py marketplace "Describe change"` (or `gateway`). Review the
generated SQL, never rewrite a merged revision, and coordinate marketplace heads with
Abd Rahman and gateway heads with Nour.

**Checkout deployment rule (migrations 0004/0005).** Never run checkout workers of
different versions at the same time: stop every marketplace worker, migrate, then start
the new version. `docker compose down` followed by `python scripts/dev.py` already does
this. Never delete `checkout_attempts` rows or clear `retired_at`: retirement tombstones
guarantee that a released key can never be charged. Downgrades are for empty test
databases only.

### Dependencies

Runtime pins are in `requirements.txt` and test tools in
`requirements-dev.txt`; the `.in` files state direct dependencies.

### Workflow

Work on a feature branch, open a pull request, review the actual diff
yourself and in a separate AI review, and merge when `quality`, `postgres` and
`compose-smoke` pass. See [docs/REVIEW_CHECKLIST.md](docs/REVIEW_CHECKLIST.md).

### Optional SMS verification

Phone verification and the one-coupon-per-verified-phone
rule are off by default. Verification needs the three Twilio settings and
`PHONE_IDENTITY_HMAC_KEY` shown in `.env.example`; the coupon rule also needs
`COUPON_REQUIRE_VERIFIED_PHONE=true`. See [docs/CONTRACTS.md](docs/CONTRACTS.md) and
[docs/threat_model/SMS_ADDENDUM.txt](docs/threat_model/SMS_ADDENDUM.txt).
