# Souq — EECE 503M Multi-vendor Marketplace

A Flask marketplace where independent Sellers list products and Buyers pay with
simulated cards and platform coupons, plus a separate payment gateway simulator.
Built by Joud, Zakaria, Roua, Abd Rahman, Mhamad and Nour for EECE 503M (Software
Security). Each service has its own PostgreSQL database. Every marketplace route
passes one central RBAC + ABAC policy module; the gateway authenticates internal
charge requests separately.

**Deployed website: [https://souq.business](https://souq.business)**

**Contents:** [Live site](#live-deployment) · [Local setup](#start-in-one-command) ·
[Accounts](#demo-accounts-and-passwords) · [Products and coupons](#sample-products-coupons-and-test-cards) ·
[Web interface](#buyer-and-seller-web-interface) · [API](#api-documentation-and-usage) ·
[Tests](#tests) · [Documentation](#documentation-map) · [Team](#team-and-contributions)

## Live deployment

Souq is deployed at **[https://souq.business](https://souq.business)**. You can use
it directly in your browser; Docker and a local installation are not required.
Payments are simulated: use `TEST-APPROVE` or `TEST-DECLINE`, never real card details.

To try the website:

1. Click **Join Souq**, enter your details and create a Buyer account. If the form
   shows **Send verification code**, enter a real email address you control, check
   your inbox for the six-digit code, and complete signup in the same browser.
2. Sign in if prompted. Click **Discover** to browse, then **Checkout** to choose
   products from one Seller, check a coupon and pay with a test card.
3. Click **My orders** to follow the order and confirm delivery after it is shipped.
4. Under **Account**, apply to sell. After Admin verification, use **Seller
   workspace** to publish products and **Seller orders** to enter tracking details.

Admin and Finance features are API-only. The seeded credentials below describe a
fresh **local** installation; they are not a promise of access to the hosted site.
Existing accounts, product stock and coupon eligibility may differ on the live demo.

Deployment automation is in
[`.github/workflows/deploy-aws-demo.yml`](.github/workflows/deploy-aws-demo.yml).
A successful CI push run on `main` triggers deployment of that exact tested revision
to the AWS demo. The workflow uses GitHub OIDC, an archived release/checksum and AWS
Systems Manager; [`scripts/deploy_aws_demo.sh`](scripts/deploy_aws_demo.sh) builds the
services, backs up both databases, applies startup migrations and checks readiness.
Host-specific environment/proxy settings and credentials remain outside the source
tree. A fresh clone uses local Compose settings, not the hosted infrastructure.

## Start in one command

You need Git, Python 3.12+ and Docker Desktop (Linux containers with Compose). Start
Docker Desktop and wait until its engine is running. Clone the repository and run
these commands in PowerShell, Terminal or your shell:

```sh
git clone https://github.com/Roua480/eece503m-multi-vendor-marketplace.git
cd eece503m-multi-vendor-marketplace
python scripts/dev.py
```

If the repository is already cloned, open a terminal inside
`eece503m-multi-vendor-marketplace` and run:

```sh
python scripts/dev.py
```

Then open **http://127.0.0.1:5000**. The first run downloads images and can take
several minutes. Application dependencies run inside Docker; installing the Python
requirements or Node.js on your computer is not necessary just to start the website.
The command:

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

The smoke check buys one unit of a seeded product. The seed never resets passwords,
stock, orders, uploaded images or coupon counters. The sample data below describes
a fresh local database; use a dedicated disposable stack when a test needs an exact
starting state.

In local Compose, only the marketplace is published, on `127.0.0.1:5000`. The gateway and both databases
have no host ports. Keep `.env` for as long as you keep the database volumes: the
stored database passwords must continue to match. After pulling new code, run
`python scripts/dev.py` again to rebuild and apply new migrations.

If startup reports that `scripts/dev.py` cannot be found, check that your terminal
is inside the cloned repository. If it reports a missing
`dockerDesktopLinuxEngine` pipe, start Docker Desktop in Linux-container mode and
wait for the engine before running the command again.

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
When signup email verification is enabled, registration requires the emailed code
before the account is created; the default local setup leaves this option off.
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

A five-minute tour of a fresh local installation:

1. Click **Sign in** and use `buyer@demo.local` with the local demo password. Click
   **Checkout**, set Demo Notebook to quantity 2, enter an address, type `WELCOME10`
   and press **Check coupon and total** ($40.00 − $4.00 = $36.00). Choose
   `TEST-APPROVE` and click **Pay**: the order is **Paid**.
2. Start another order and pay with `TEST-DECLINE`: the order is **Failed** and stock is
   unchanged. Try `EXPIRED10`: it is refused before any payment.
3. Click **Account**, then **Sign out everywhere**, and sign in as `seller@demo.local`.
   Click **Seller workspace**, then **Seller orders**, enter a tracking number on the
   Paid order and press **Mark shipped**. Under **My products**, create a draft,
   optionally choose a product photo, edit it and click **Publish draft**.
4. Back as the Buyer, click **My orders**, expand **Order details** on the Shipped order and
   press **Confirm delivery**: it becomes **Delivered**.
5. As `unverified@demo.local`, click **Seller workspace**: the Draft can be edited but there is no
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
- **Signup email.** Configurable email ownership checks use Resend and browser-bound,
  one-time six-digit codes. Codes expire after ten minutes; resends and guesses are
  limited. Account creation succeeds only after verification when this mode is enabled.
- **Order history.** Buyer/Seller orders and Finance payments support keyset pagination
  with `limit` (1–100) and `after`, returning `items` and `next_after`. Order pages
  expose navigation; product lists retain a 100-entry cap.
- **Sessions.** Roles, verification and suspension are read from the database on every
  request. Sessions end after eight hours; logout, password change and suspension revoke
  existing sessions immediately. Browser mutations require CSRF, and login, coupon checks
  and checkout are rate-limited.
- **Audit log.** JSON lines on the marketplace's standard output
  (`docker compose logs marketplace`): logins, authorization decisions, payments, order
  state changes and Admin operations, with no passwords, tokens or addresses.

Part F of the [submission threat model](docs/threat_model/Souq_Threat_Model_Final.pdf)
and [docs/SECURITY.md](docs/SECURITY.md) record residual risks. A charge whose order
can never complete needs manual reconciliation. Local development uses HTTP, and
the hosted site uses HTTPS. Log access and retention decisions remain open.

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
with its own disposable databases, because it uses up demo stock and coupons and
waits for rate-limit windows. Do not run destructive attack tests against the hosted
site or shared data. Test evidence per feature
and threat is in [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md).

## Documentation map

| File | Purpose |
| --- | --- |
| [docs/openapi.yaml](docs/openapi.yaml) | Every endpoint: request, response, action, policies, owner |
| [Souq final threat model (PDF)](docs/threat_model/Souq_Threat_Model_Final.pdf) | Official submission security document, including the AWS demonstration deployment extension |
| [Supporting threat model v2 (HTML)](docs/threat_model/Marketplace_Threat_Model_v2.html) | Original numbered sections and detailed traceability |
| [docs/SECURITY.md](docs/SECURITY.md) | Entry point to the threat model and its evidence rules |
| [docs/CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md) | What each of the six members built |
| [docs/CONTRACTS.md](docs/CONTRACTS.md) | Architecture, transaction rules and internal interfaces |
| [config/authorization.yaml](config/authorization.yaml) | Role grants and P1–P4 assignments used at runtime |
| [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) | Test evidence per feature and threat |

The assignment brief governs the requirements; the contract files record the team's
implementation choices.

## Team and contributions

| Member | Contributions | Representative implementation |
| --- | --- | --- |
| Joud | Buyer registration/account pages, session security, Admin operations, Buyer checkout/recovery UI, optional phone verification and secure product images | `marketplace/accounts.py`, `auth.py`, `phone.py`, `product_images.py`, `assets/accounts.js` |
| Zakaria | Two-service starter, centralized RBAC/ABAC and configurable permission matrix, audit logging, one-command startup, CI and cross-feature integration | `marketplace/policy.py`, `audit.py`, `config/authorization.yaml`, `scripts/dev.py`, `.github/workflows/ci.yml` |
| Roua | Seller product management and pages, inventory, order shipping, storefront design and suspended-Seller catalog visibility | `marketplace/product_routes.py`, `seller_order_routes.py`, `seller_pages.py`, `services/inventory.py`, templates |
| Abd Rahman | Checkout orchestration and pricing, transactional stock/coupon updates, idempotency, recovery/lease fencing and marketplace migrations | `marketplace/services/checkout.py`, `checkout_input.py`, `pricing.py`, `checkout_routes.py`, `migrations/marketplace/` |
| Mhamad | Coupon definitions, validity/discount/redemption rules, Finance APIs, Buyer coupon preview and Finance locked-actor recheck | `marketplace/services/coupons.py`, `coupon_routes.py` |
| Nour | Independent payment gateway and charge persistence, signed-response verification/client, Buyer order history and delivery confirmation | `gateway/`, `shared/payments.py`, `marketplace/services/gateway_client.py`, `buyer_order_routes.py` |

**[docs/CONTRIBUTIONS.md](docs/CONTRIBUTIONS.md) describes each member's contribution in
detail**, with the code, tests and merged pull requests behind it. The threat model
is joint work by **Roua, Mhamad and Joud**, with every member contributing controls
and evidence for their component; integration and review are shared team work.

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
`compose-smoke` pass.

### Optional signup email verification

The current `main` supports email-verified public signup through Resend. Local
Compose defaults to `REQUIRE_SIGNUP_EMAIL=false`, so the seeded/local walkthrough
does not require email delivery. To enable verification, set
`REQUIRE_SIGNUP_EMAIL=true` and a valid `RESEND_API_KEY` in the local `.env` or
hosting secret configuration, then rebuild the marketplace service. Missing API
configuration refuses startup when verification is enabled. Keep the API key out
of Git; the sender is `Souq <login@souq.business>` and requires the corresponding
verified sending domain in Resend.

The signup form then shows **Send verification code**, **Email verification code**
and **Resend code**. Complete it in the browser that requested the code. The email
code is valid for ten minutes, has at most five failed attempts, and can be
requested again after a one-minute cooldown. Successful verified signup signs the
Buyer in. The API requests a code with `POST /api/auth/register/code` and submits
`code` alongside the normal registration fields to `POST /api/auth/register`;
both requests require CSRF. This feature sends signup codes, not password-reset
or order-confirmation emails.

### Optional SMS verification

Phone verification and the one-coupon-per-verified-phone
rule are off by default. Verification needs the three Twilio settings and
`PHONE_IDENTITY_HMAC_KEY` shown in `.env.example`; the coupon rule also needs
`COUPON_REQUIRE_VERIFIED_PHONE=true`. See [docs/CONTRACTS.md](docs/CONTRACTS.md) and
[Appendix C of the supporting v2 model](docs/threat_model/Marketplace_Threat_Model_v2.html#appC)
for SMS verification and checkout recovery.
