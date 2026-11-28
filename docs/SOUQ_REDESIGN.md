# Souq presentation redesign

November 28, 2026. Assessment: **Ready for independent review with documented limitations**.
This is the user's selected branding proposal, not a unanimous team decision.
Bundled imagery is provisional and reversible pending the team's decision.

## Git and scope

- Working branch: `ui/souq-redesign`.
- Base: fetched `origin/main`, `9e3839f97757c65eca691bdf88ddf846d6c19391`, which merges reviewed Seller PR #20.
- Initial tracked working tree was clean. Untracked `lecture slides/` was excluded and untouched.
- Local `main` remains `d6595951492fc620f336b3284a15e4d14a19f949`; it was neither switched to, modified nor merged.
- No redesign commit, push, PR, publication or merge was performed. Changes remain uncommitted on the requested feature branch.
- The initial redesign/corrections left backend routes and policy untouched. The later explicitly requested account split adds only GET `/account`, central `account.page` and its HTML OpenAPI operation; existing mutation APIs, policy rules, models, seeds, migrations, Python dependencies and Docker configuration remain unchanged. Bootstrap 5.3.8 CSS is bundled locally. QA tooling and the existing CI command cover the CSS/theme work.

## What changed

A common shell gives every existing HTML page the Souq name, interlocking lavender/sky rings,
exact tagline **Your everyday discoveries**, navigation, footer, skip link and theme control.
System fonts avoid network fonts. Original local outline icons share a consistent stroke style.

The storefront has a lavender/sky hero, decorative still life, real product search and catalog,
illustrated product cards, a factual feature strip and a short introduction. No categories,
ratings, reviews, fake counts, newsletters, wishlists or return guarantees were added.
Login/registration have a coordinated split layout. Checkout retains the real selection and
recovery controls in a responsive two-column layout; its summary displays the existing
server quote, not a fabricated client total. Buyer history and Seller pages use readable
status badges, details, empty states and a Seller sidebar. API documentation remains the
existing downloadable contract page; Admin/Finance remain API-only. Existing JSON errors
and HTTP status behavior remain unchanged, while existing in-page alerts are styled.

CSS tokens centralize light/dark palettes, text, spacing, radii, shadows, buttons, cards,
controls and states. Responsive rules cover desktop, tablet and narrow screens without a
new navigation controller. Semantic text accompanies status colors. Controls have visible
focus, 44px primary touch targets, and stronger input borders. Motion is limited to short
hover/theme transitions and disabled by prefers-reduced-motion. Exact observed color-pair
contrast ratios ranged from **4.70:1 to 15.83:1** across 16 main text/button/status checks;
this calculation is not a complete WCAG or browser accessibility audit.

## Theme delivery without new endpoints

The current app disables Flask static serving and exposes fixed protected asset URLs.
The brief prohibits adding/changing routes, OpenAPI and CSP. Consequently:

- Static SVG art is included from fixed, repository-controlled Jinja paths. No user attribute
  constructs a path or URL. Missing decorative art uses `ignore missing`; names/prices/forms remain usable.
- The original `accounts.js` controller is unchanged before an appended, isolated theme IIFE.
  A parser-blocking load in the shared head applies the visual preference before the body
  paints. At this point no forms exist, so the existing controller does nothing and makes
  no requests. Register/checkout retain their original deferred controller load for form
  setup. The theme's root marker prevents double event registration.
- The theme follows the system until explicitly selected. It stores only `souq-theme=light`
  or `dark` in localStorage. Storage failures fall back gracefully. No cookies, identity,
  checkout state, API requests or authentication behavior are used for theming.
- Verified separately: the original controller prefix equals the base file after trailing
  whitespace normalization. Base SHA256: `0ccdde53cba473e7ca8fecd993e8383a7b659c09269fa28d475f8e9f9ba78bbe`.
  `seller.js` is unchanged. F05 adds exactly one presentation assignment to `buyer-orders.js`: the badge data-status becomes Delivered only inside its existing validated success branch. Request, CSRF, validation and error behavior are unchanged.

## Imagery and logos

All drawings are original SVG source created for this project from the user's visual direction,
not downloaded photos or copied third-party assets. The only new framework dependency is locally
bundled Bootstrap CSS (MIT). There are no external runtime scripts/fonts/images, uploads,
product image fields or image-fetching logic.

The illustration macro maps only the exact demo name `Demo Notebook` to a notebook drawing;
all other products use a branded parcel. Every product image is labelled **Illustration**.
The hero is a decorative plant/mug/headphones/lamp composition, not a photo of inventory.
The mapping lives entirely in `_souq_ui.html` and is readily removable without business changes.
It is provisional, including the Souq name/tagline/logo; team approval has not been asserted.

Standalone light/dark horizontal logos and a compact favicon SVG are provided. Navbar uses
the compact inline mark plus a theme-aware HTML wordmark. The favicon asset is **not wired
into the browser**: serving a new SVG URL would require a new route/OpenAPI entry, while a
data/blob favicon would violate existing CSP. Likewise, photography was replaced by the
brief's SVG fallback because a new image-serving route was out of scope. A future approved
static-asset route can serve these files and photographs without weakening CSP.

## Preservation evidence

Before implementation, captured form inventories for 21 authorized role/page combinations.
The regression fixture compares form actions/methods, input names/values, IDs, constraints,
CSRF fields, functional data attributes and button properties. Only random UUIDs, the CSRF
value and row order are normalized; the new non-submitting theme button is excluded.
Existing tests still cover ownership, verification, state-dependent shipping/delivery,
revocation, suspension, CSRF, integer money, checkout recovery and malicious stored text.

The initial existing-test adjustment extends the Seller page's exact script allowlist from
`[/assets/seller.js]` to `[/assets/accounts.js, /assets/seller.js]`. It still rejects any
extra/inline injected script; no authorization, escaping or functional assertions were removed.
New SVG checks reject executable/foreign/external references, and the search test checks XSS.
The review corrections additionally strengthen Buyer-controller assertions for badge state on
success and failure, and replace only the obsolete smoke homepage text assertion. All other
smoke assertions remain unchanged. Form-ancestry tests now complement the flat inventories.

No endpoint, method, API payload, schema, central grant or security header was changed.
All mutation fields and state conditions remain in their existing templates and handlers.
The catalog's previous float display expression was replaced by exact integer quotient/
remainder presentation formatting; no monetary business logic changed.

## Initial redesign validation (historical)

Environment: repository `.venv`, Python 3.13.9 on Windows; Node 22.20.0.
The table below preserves the initial implementation-stage evidence. Current independently
executed correction results, including Linux/PostgreSQL and Compose, follow in the next section.

| Check | Before | After |
| --- | --- | --- |
| `.venv/Scripts/python.exe -m pytest` | 1219 passed, 99 skipped, 0 failed/errors; 313.51s | 1242 passed, 99 skipped, 0 failed/errors; 411.68s |
| `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs` | 69 passed, 0 failed/skipped | 69 existing tests continue passing |
| Same Node command plus `tests/souq_theme.test.cjs` | New tests absent | 74 passed, 0 failed/skipped |
| Focused `tests/test_seller_pages.py tests/test_buyer_orders.py tests/test_http.py` | Included in baseline | 80 passed |
| `tests/test_souq_presentation.py` | New tests absent | 24 passed, 0 failed/skipped |
| Final presentation + Buyer/Seller empty/error focused checks | New scope | 26 passed in 8.43s, 0 failed/skipped |
| `.venv/Scripts/python.exe -m ruff check .` | Passed | Passed |
| `.venv/Scripts/python.exe -m ruff format --check .` | Passed | Passed |
| `git diff --check` | Passed | Passed |

The full after-run collected 23 presentation cases before the additional missing-art test
was added; the final focused run includes that additional case and the last empty-state
markup refinements. The full result plus that separately verified case covers all current
tests. All baseline PostgreSQL skips require dedicated test databases; none were disabled for this
redesign. No new transaction or migration work was introduced. At that initial stage,
Compose smoke and PostgreSQL races had not been run by the implementation chat. The supplied
independent review subsequently identified F01 and executed 99 PostgreSQL cases; the
correction-phase reruns below are separate, newly executed evidence. Remote CI and real
gateway integration are still not claimed.

## Visual verification and remaining limits

The browser access host is unavailable. Native browser fallback was stopped by Computer Use
because it could not confidently determine the current URL. No browser barriers were bypassed.
Therefore there are **no application screenshots**, no manual light/dark desktop/mobile
walkthrough, no browser console/resource inspection, and no actual browser verification of
registration/login/logout, Seller application/product mutations, coupons/payment outcomes,
shipping/delivery or staff docs. Rendered HTML and controller/HTTP tests are distinct evidence.

Local SVG/logo raster previews were inspected; the SVG renderer has limited gradient support,
so these previews do not establish browser fidelity or replace application screenshots.
The supplied visual composition guided the source/layout review, but full visual acceptance
remains with a real browser. No claim of complete WCAG compliance is made.

Run `python scripts/dev.py` to rebuild the local stack, then visit `http://localhost:5000`.
Use the README seed credentials for Buyer, verified Seller and unverified Seller checks.
Check the sun/moon toggle and narrow layouts on every page, account/recovery feedback,
long product/address/tracking text, and missing/unknown image fallbacks. Gateway remains
unmerged in this base, so real approval/decline walkthroughs may remain unavailable (501).

T42, gateway integration, remaining risk decisions, and other owners' business work remain
outside scope. The user supplied a completed independent review identifying F01-F07. These
corrections have author self-review; another independent review remains pending. Do not merge
based solely on these tests. Branding/imagery remain a proposal, with no teammate messages
sent. No publish/push/PR action is authorized by this task.

## Targeted corrections after the supplied independent review

The user explicitly required **Bootstrap 5 + Jinja2 + custom Souq CSS** for this stage.
This user instruction governs the redesign while the existing contract's optional-Bootstrap
wording remains unchanged. It is not represented as a unanimous team decision.

### Finding-by-finding resolution

| Finding | Implementation and files | Verification/status |
| --- | --- | --- |
| F01 High: smoke homepage assertion | `scripts/smoke.py` retains HTTP 200 and now requires Souq, the exact tagline, catalog collection ID and search field. The obsolete literal alone was replaced. All readiness/catalog/auth/CSRF/policy/checkout/logout checks remain intact. | Documented Compose rebuild passed; complete smoke passed locally. Final rebuilt-bundle confirmation recorded below. No remote CI claim. |
| F02 Medium: Bootstrap missing | Local `vendor/bootstrap-5.3.8/bootstrap.min.css`, MIT `LICENSE`, provenance `README.md`; `scripts/build_styles.py`; editable `souq.css`; generated `site.css`; existing page templates. | Actual HTTP 200 CSS response contains Bootstrap before Souq overrides and matches the final working bundle. Tests assert the bundle is current, compiled framework rules exist and templates use real components/grid. Visual compatibility remains a browser acceptance check (F07). |
| F03 Medium: mobile accessible names | `souq_base.html` gives Account and staff API-documentation links persistent aria-labels without changing destinations/roles or compact CSS. Theme/brand/search controls were also inspected; their names remain available. | Buyer/Finance role regression checks assert names independently of hidden spans. Screen-reader/browser evaluation remains under F07. |
| F04 Low: search punctuation | `catalog.html` uses explicit `&ldquo;`, `&rdquo;`, `&middot;` entities, retaining autoescaped query text and the original clear-search URL. | Positive punctuation and malicious-query regression passed; query name q and search handlers unchanged. |
| F05 Low: stale Delivered style | `buyer-orders.js` updates dataset.status only beside the existing visible-text update after the unchanged successful response condition. `buyer_orders_ui.test.cjs` now checks both success and failure states, including the other order remaining Shipped. | JavaScript success/failure tests passed. No endpoint, payload, CSRF, ownership, transition or error behavior changed. |
| F06 Low: favicon unused | Existing `visuals/souq-favicon.svg` retained. No favicon URL, route, data/blob URI or CSP exception was added. All existing asset routes serve fixed CSS/JS files; none can serve the SVG. | Explicit permitted limitation: integrating the icon requires a separately approved fixed local asset URL. Not implemented under the current no-route-change scope. |
| F07 Informational: rendered acceptance | Browser availability was checked once after kernel reinitialization; inventory again reported the browser access host unavailable. No repeated native fallback, barriers bypassed or screenshot claims. | Unverified: desktop/tablet/mobile rendering, exact reference fidelity, live console/network/keyboard and computed-theme checks. Precise manual steps follow. |

### Bootstrap integration and security

Selected **Bootstrap 5.3.8, CSS only** from the official pinned tag:

- https://raw.githubusercontent.com/twbs/bootstrap/v5.3.8/dist/css/bootstrap.min.css
- https://raw.githubusercontent.com/twbs/bootstrap/v5.3.8/LICENSE
- Version documentation: https://getbootstrap.com/docs/5.3/getting-started/download/
- License: MIT, copyright 2011-2025 The Bootstrap Authors. Full license and CSS notice retained.
- Upstream CSS SHA256: `d85327d99c7a3ee1f9b5d0500d1370acea3ad2db39c163c2f51f232baedbdede`.

No CDN, Bootstrap JavaScript, Popper, Sass toolchain or new Python package is required.
The existing protected `/assets/site.css` serves one deterministic bundle: Bootstrap first,
then Souq. This is necessary because the app has fixed asset routes and the task prohibits
adding one just for the framework. The stdlib-only builder removes the unserved source-map
comment and relocates @charset; the vendored upstream file remains intact.

Meaningful usage: all existing visible form inputs/textareas use `form-control`, labels use
`form-label`, the simulated-card select uses `form-select`, buttons use `btn btn-primary`,
status labels use `badge`, product cards use `h-100`, and the Seller creation fieldset uses
Bootstrap `row g-3`, `col-12` and responsive `col-sm-6` columns. The existing shared container
uses Bootstrap's container foundation with Souq width refinements. No tables existed, so no
unnecessary table was introduced merely to claim framework usage.

Souq's brand tokens map Bootstrap body/link/border variables and button components to both
themes. Custom grid declarations for the Seller creation fieldset were removed so Bootstrap
actually supplies that responsive grid. Existing Souq store/order layouts remain intact.
The used select overrides Bootstrap's data-image caret with the existing CSS chevron; no
image CSP allowance was added. Explicit form/button focus-visible rules restore Souq's
keyboard outline after Bootstrap's focus reset. Prefer editing souq.css, then rebuilding.

```text
.venv/Scripts/python.exe scripts/build_styles.py
.venv/Scripts/python.exe scripts/build_styles.py --check
```

### Current post-correction verification

| Command/check | Actual result |
| --- | --- |
| `.venv/Scripts/python.exe -m pytest` | **1251 passed, 99 skipped**, 0 failures/errors; 314.30s; 1350 collected |
| Four-file Node command below | **74 passed**, 0 failures/skips |
| `pytest tests/test_souq_review_corrections.py tests/test_souq_presentation.py -xq` | **32 passed**, 0 failures/skips; 10.36s |
| Final strengthened `pytest tests/test_souq_review_corrections.py -q` | **8 passed**, 0 failures/skips; 2.70s |
| Linux Python 3.12 `pytest -m postgres --tb=short -q -o cache_dir=/tmp/souq-pytest-cache` | **99 passed, 1251 deselected**, 0 failures/errors/skips; 44.43s |
| Both Alembic upgrades and drift checks | Passed in dedicated disposable databases |
| Both Alembic downgrade/upgrade cycles | Passed in dedicated disposable databases |
| Linux `python -m pip check` | No broken requirements |
| `python scripts/dev.py` | Final documented rebuild/startup passed; all four project services healthy |
| `python scripts/smoke.py` | Passed; readiness, catalog, CSRF, login, policy denial, checkout and logout all completed |
| Actual HTTP `/assets/site.css` probe | 200, text/css; exact final bundle; Bootstrap before Souq; original CSP unchanged |
| Ruff lint, Ruff formatting, `git diff --check`, CSS bundle `--check` | Passed |

```text
.venv/Scripts/python.exe -m pytest
.venv/Scripts/python.exe -m pytest tests/test_souq_review_corrections.py tests/test_souq_presentation.py -xq
.venv/Scripts/python.exe -m pytest tests/test_souq_review_corrections.py -q
node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs tests/souq_theme.test.cjs
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe scripts/build_styles.py --check
git diff --check
python scripts/dev.py
python scripts/smoke.py
```

The Windows full run skips only the same 99 cases that require dedicated database URLs.
All 99 were actually rerun successfully in Linux; they were not skipped or disabled there.
The final targeted run additionally covers the strengthened form-association and focus checks.
Initial targeted execution exposed a transport-newline equality issue (CRLF versus LF),
which was corrected by normalizing only transport newlines; no CSS-content assertion was
removed. A local unused-variable lint finding was corrected. Final checks pass.

Disposable execution used `.local/run_souq_pg_review.py` (ignored QA helper), a new labeled
network, a fresh postgres:17-alpine container with tmpfs database storage and no published
ports, and a Python 3.12 runner based on the built marketplace image. The repository was
mounted read-only at /src. Random test credentials were generated locally and never logged.
Separate marketplace_test and gateway_test databases were created there. Test dependencies
were installed only in the disposable runner. No demo database URL or volume was used.
The helper recorded exit 0 and removed its own two containers and network; a subsequent
Docker label query independently confirmed no QA resources remained.

Inside the disposable runner, exact core commands were:

```text
python -m pip install --disable-pip-version-check --no-cache-dir -r requirements-dev.txt
python -m pip check
python -m alembic upgrade head
python -m alembic check
python -m alembic -n gateway upgrade head
python -m alembic -n gateway check
python -m pytest -m postgres --tb=short -q -o cache_dir=/tmp/souq-pytest-cache
python -m alembic downgrade base
python -m alembic upgrade head
python -m alembic -n gateway downgrade base
python -m alembic -n gateway upgrade head
```

No remote quality/postgres/compose-smoke CI run occurred; local equivalents are distinct.
Existing gateway 501 behavior is preserved and accepted by the unchanged smoke dependency
check. No gateway approval/decline or T40/T42 completion is claimed by this task.

### Final preservation and manual acceptance

`test_souq_review_corrections.py` checks actual control ancestry: login hidden CSRF and submit
button, registration fields, checkout product inputs/payment controls, each account/phone/
seller-application form, and Seller create/edit/publish/shipping controls. Nested forms fail.
It also checks persistent mobile link names, escaped readable search feedback, framework
asset loading, actual Bootstrap template classes, and CSS bundle freshness. The original
21 flat inventories and existing functional/security tests remain intact.

Cumulative diff review against 9e3839f includes all tracked and untracked redesign files.
No backend application route, method, authorization/config, model/migration, gateway,
coupon/stock/checkout transaction code, API contract or security header changed. The original
account-controller prefix and Seller controller remain unchanged. The Buyer controller's
one added line is presentation-only. Lecture PDFs, personal files, .env and ignored QA
artifacts are excluded from the review patch and any future feature commit. Main and HEAD
remain at their recorded commits; staging is empty; all work remains uncommitted.

Manual acceptance is still required; the rebuilt app is already running at
http://localhost:5000. For each of **1440px, 768px, 390px and 320px**, use browser DevTools
responsive mode at 100% zoom, and repeat in light and dark mode:

1. Visit `/`, `/login`, `/register`, `/checkout`, `/orders`, `/seller`, `/seller/orders`, and
   `/api/docs` with appropriate README demo accounts. Confirm hierarchy, palette, logo and
   hero against the attached references. Check for horizontal overflow and long-content wrapping.
2. Toggle theme, navigate and reload; confirm persistence. Inspect Network: `/assets/site.css`
   must be 200 and include Bootstrap before Souq. Check Console for errors/CSP violations.
3. At 390/320px, inspect Account and staff API-docs links in the Accessibility pane: names
   must remain Account/API documentation even while the text span is hidden. Tab through
   links, theme control and every form; verify the lavender focus outline and proper labels.
4. Search for a normal term and HTML-like text. Confirm readable quotation/separator copy,
   literal escaped text, and working Clear search. Check no missing-art layout breakage.
5. Test registration/login/logout and Seller application where appropriate. For Sellers,
   create/edit a draft and verify unverified accounts cannot publish. Compare create-form
   columns at 768/390px to confirm Bootstrap wrapping preserves Souq's appearance.
6. When real Paid/Shipped fixtures are available through the permitted workflow, check
   shipping/delivery. After a successful delivery, both visible text and data-status should
   be Delivered immediately. Failure must retain the prior state. Empty lists and gateway
   501 integration messages are expected when those modules/orders are unavailable.
7. Inspect the API-documentation download, checkout recovery and coupon feedback. Do not
   confuse an absent embedded Swagger UI or pending real gateway with a redesign defect.
8. The Souq browser favicon is still absent by the explicit F06 serving limitation; this is
   not silently counted as visually verified. Its source asset is retained for an approved URL.

F01-F05 are implemented and supported by tests/HTTP checks. Bootstrap's computed layout,
actual screen-reader behavior, console output and exact visual fidelity remain unverified
until F07's browser checks are completed. F06 is explicitly deferred within the allowed
exception. Branding and provisional SVG imagery still require the team's eventual decision.
**Ready for another independent review with these documented limitations; no final visual
acceptance is declared.** Nothing was committed, pushed, published, opened as a PR or merged.

## Later user-requested account page separation

The user explicitly requested account settings on a different page from checkout.
This supersedes the earlier presentation-only route freeze **only for this split**.
`GET /account`, endpoint `account_page`, uses central `account.page` with Buyer grant
(including Buyer+Seller), preserving the forms' previous scope. The matching OpenAPI
HTML operation and independent grant expectations are updated together. No existing
mutation API, session, CSRF, stock, payment or transaction behavior changed.

All original phone, password, Seller-application and logout controls now live in
`account.html`. Their IDs, fields, limits and controller URLs are unchanged. A separate
result live region is retained. The controller exits before checkout initialization
on the account page and does not read/clear checkout recovery storage. Checkout's
purchase and recovery UI is retained, with its own feedback. Shared navigation,
Seller sidebar, footer and authenticated Become a seller links use `/account`.
Admin/Finance API-only scope is retained; their account APIs are not changed.

Original form fixtures remain intact. For the three original checkout inventories,
the regression now compares the combined checkout/account controls, preserving every
original field while allowing the requested relocation. Ancestry tests now inspect
account forms on `/account`. New role/session, separation, navigation and real-CSRF
password-handler tests are in `tests/test_account_page.py`. Existing accounts.js is
unchanged by this split. Documentation and contract changes should be included in
Joud's integration handoff; no teammate notification or approval is claimed.

Account split validation: `.venv/Scripts/python.exe -m pytest`: **1270 passed, 99 PostgreSQL skips**, 0 failures/errors, 719.71s. Targeted account/page/contract/matrix run: **283 passed** in 39.13s. Final dedicated account tests (including malicious stored-name checks): **13 passed** in 5.78s. Four-file Node suite: **74 passed**. Ruff lint/format, CSS bundle check and whitespace check passed. `python scripts/dev.py` rebuilt the stack successfully; `python scripts/smoke.py` passed including the added authenticated `/account` GET assertion. Existing checkout and logout smoke checks remain. No commit, push, publication, PR or merge..
The earlier 99-pass PostgreSQL result belongs to the review-correction stage; it was
not rerun for this read-only page move. No transaction or migration implementation changed.

## Later user-requested browser sign-in destination

The user reported that form sign-in displayed `/api/auth/me` JSON instead of the
website. Successful HTML POST `/login` now has a fixed server-selected 302 destination:
`/` for ordinary sessions, and the existing permitted `/api/auth/me` only while an
Admin must complete credential bootstrap. No client `next` parameter is followed.
JSON POST `/api/auth/login`, signed sessions, CSRF, credential checks, login limits,
audit events, bootstrap enforcement and existing role grants are unchanged.

The sole handler change is the final redirect expression in `marketplace/routes.py`.
The HTML operation's OpenAPI description/Location documentation and CONTRACTS.md
record the requested behavior. Tests in `tests/test_http.py` assert the storefront
landing for Buyer, verified/unverified Seller and Finance, and the bootstrap Admin
exception, while ignoring an untrusted external next query. The existing HTML-login
test now also asserts Location `/`. Targeted HTTP/contract checks: **42 passed**.
After `python scripts/dev.py`, a real hidden-CSRF form login against the running
Compose app returned **302 Location /** and then **200 Souq HTML**. This is HTTP
flow verification, not a rendered-browser walkthrough.

Login landing validation: `.venv/Scripts/python.exe -m pytest` completed with **1,275 passed, 99 skipped in 371.21s**. The skips require dedicated PostgreSQL test database URLs; PostgreSQL tests were not rerun for this redirect-only correction. Ruff lint, Ruff formatting and Git whitespace checks passed. No commit, push, PR or merge.

## Complete changed-file inventory

47 cumulative redesign/correction/account-split/login-landing files; no deletions.

### CI coverage

- `.github/workflows/ci.yml` (modified)

### Presentation and page route

- `marketplace/assets/accounts.js` (modified)
- `marketplace/assets/buyer-orders.js` (modified)
- `marketplace/assets/site.css` (modified)
- `marketplace/assets/souq.css` (added)
- `marketplace/assets/vendor/bootstrap-5.3.8/LICENSE` (added)
- `marketplace/assets/vendor/bootstrap-5.3.8/README.md` (added)
- `marketplace/assets/vendor/bootstrap-5.3.8/bootstrap.min.css` (added)
- `marketplace/routes.py` (modified)
- `marketplace/templates/_souq_ui.html` (added)
- `marketplace/templates/account.html` (added)
- `marketplace/templates/buyer_orders.html` (modified)
- `marketplace/templates/catalog.html` (modified)
- `marketplace/templates/checkout.html` (modified)
- `marketplace/templates/docs.html` (modified)
- `marketplace/templates/login.html` (modified)
- `marketplace/templates/register.html` (modified)
- `marketplace/templates/seller.html` (modified)
- `marketplace/templates/seller_base.html` (modified)
- `marketplace/templates/seller_orders.html` (modified)
- `marketplace/templates/souq_base.html` (added)
- `marketplace/templates/visuals/notebook.svg` (added)
- `marketplace/templates/visuals/parcel.svg` (added)
- `marketplace/templates/visuals/souq-favicon.svg` (added)
- `marketplace/templates/visuals/souq-logo-dark.svg` (added)
- `marketplace/templates/visuals/souq-logo-light.svg` (added)
- `marketplace/templates/visuals/souq-mark.svg` (added)
- `marketplace/templates/visuals/still-life.svg` (added)

### Page access configuration

- `config/authorization.yaml` (modified)

### QA tools

- `scripts/build_styles.py` (added)
- `scripts/smoke.py` (modified)

### Tests and preserved baseline fixture

- `tests/buyer_orders_ui.test.cjs` (modified)
- `tests/fixtures/souq_form_contracts.json` (added)
- `tests/souq_theme.test.cjs` (added)
- `tests/test_account_page.py` (added)
- `tests/test_accounts.py` (modified)
- `tests/test_authorization_matrix.py` (modified)
- `tests/test_http.py` (modified)
- `tests/test_seller_pages.py` (modified)
- `tests/test_souq_presentation.py` (added)
- `tests/test_souq_review_corrections.py` (added)

### Documentation and HTML contract

- `README.md` (modified)
- `docs/ACCEPTANCE.md` (modified)
- `docs/CONTRACTS.md` (modified)
- `docs/SOUQ_REDESIGN.md` (added)
- `docs/STATUS.md` (modified)
- `docs/openapi.yaml` (modified)

The later account split explicitly authorizes the one new read-only route, central page action and OpenAPI HTML operation described above. Existing mutation APIs, security controls, service boundaries and model/migration histories remain unchanged. QA, documentation and test edits preserve and verify the requested behavior.

Self-review examined the diff against the recorded base, preservation of form/controller
contracts, bounded template-only image selection, CSS/theme storage scope and unchanged
backend/security files. Ready for independent review **with the visual, favicon, photography,
remote-CI and team-decision limitations above**.


## Local integration of main after final review (November 28, 2026)

This section supersedes earlier statements that the redesign is uncommitted or that
its original account-controller prefix is still the current prefix. Earlier validation
sections describe their named historical snapshots, not this integration.

The user authorized committing exactly the 47 reviewed redesign files, creating a local
backup, fast-forwarding local main, merging main into the feature branch and validating
the result. No push, PR, force-push, reset, rebase or merge of the redesign into main was
performed. The unrelated untracked `lecture slides/` directory remains excluded.

- Reviewed redesign commit: `c887651a010ef9b1acd34b8f876df59a7c0294dc`.
- Local backup: `backup/souq-redesign-before-main-20261128`, pointing to that commit.
- Fetched main: `a08612e4967a14e640d4b23653a0b54e24e92fd4`.
- Local main was updated from `d659595` using `git pull --ff-only origin main`.
- Merge into `ui/souq-redesign`: `32d85b4fc373588acac630724c1318893c8e55d8`.

### Imported main changes

The redesign already included PR #20. Newly imported history contains PR #21
(`771cabc`: checkout lease follow-up), PR #22 (`0703205`: browser order-summary
validation), and PR #23 (`a08612e`: deployment/attempt-wait documentation).
Non-merge commits since the redesign base are:

- `5695180`: fencing token, bounded attempt-row wait and lease release on failed retirement.
- `9bdfe03`: second-review checkout lease corrections.
- `774b31e`: validate returned and saved order summaries before completing payment.
- `c85463f`: preserve recovery for malformed order responses.
- `81d4147`: document checkout response validation in OpenAPI.
- `6dd0099`: record checkout order validation status.
- `bc27f88`: record checkout validation acceptance evidence.
- `e153593`: encode the checkout status update as UTF-8.
- `b0b71d2`: deployment rule and precise attempt-row wait bound.

The history also contains merge `345d1f7`, which preserved checkout and Seller
validation evidence when main was incorporated into Joud's feature branch.

### Conflict resolution and preservation

The only Git conflict was an append conflict in `docs/STATUS.md`. Both the Souq
status/account/login sections and Joud's checkout-response validation section were
retained, with conflict markers removed. No current/incoming side was selected wholesale.

The auto-merged `accounts.js` was inspected against both parents: its functional
controller prefix equals main, and its appended Souq theme code equals `c887651`.
The malformed-response checks retain recovery and cannot mark an invalid response as a
completed order. Souq templates, custom/generated/vendor CSS, illustrations, Buyer badge
update, authorization configuration and route changes equal the reviewed redesign commit.
Checkout services, models, migrations and upstream checkout tests equal main.

This preserves central RBAC/ABAC, DB/session attributes, CSRF, integer-cent validation,
server totals, payment bindings, permanent attempt retirement and T12/T40 recovery.
Migration `0005_checkout_lease_token` follows `0004_checkout_attempt_lease`; no existing
revision was edited. No new endpoint or business decision was introduced by conflict
resolution. T40 real-gateway integration and T42 remain outside this integration.

### Verification of the merged implementation

- `.venv/Scripts/python.exe -m pytest`: **1279 passed, 101 skipped**, no failures/errors, 814.41s; 1380 collected. All skips require dedicated PostgreSQL URLs and passed separately below.
- `node --test tests/account_ui.test.cjs tests/buyer_orders_ui.test.cjs tests/seller_ui.test.cjs tests/souq_theme.test.cjs`: **102 passed**, no failures/skips.
- `.venv/Scripts/python.exe .local/run_souq_pg_review.py`: **101 PostgreSQL passed, 1279 deselected**, no failures/errors/skips, 63.11s; disposable Linux Python 3.12/PostgreSQL 17 databases. Both histories passed upgrade, drift and downgrade/upgrade; dependencies passed `pip check`. Owned QA containers/network were removed; demo volumes were not used for destructive tests.
- `.venv/Scripts/python.exe -m ruff check .`: passed.
- `.venv/Scripts/python.exe -m ruff format --check .`: passed, 109 files formatted.
- `.venv/Scripts/python.exe scripts/build_styles.py --check`: bundle current.
- `git diff --check` and staged/merge whitespace checks: passed.
- `docker compose stop marketplace`, then `docker compose up --build --wait --wait-timeout 180`: passed; the old worker was stopped before migration/startup to avoid mixed pre-0005/0005 checkout workers. Database volumes and retirement tombstones were preserved.
- `.venv/Scripts/python.exe scripts/smoke.py`: complete smoke passed, including readiness, catalog, CSRF, login, account, policy denial, checkout and logout.
- `docker compose exec -T marketplace python -m alembic current`: `0005_checkout_lease_token (head)`.
- `docker compose exec -T gateway python -m alembic -n gateway current`: `0001_gateway (head)`.
- `docker compose ps --format '{{.Service}} {{.State}} {{.Health}}'`: all four services running and healthy.

The isolated QA helper runs the exact Alembic/test commands documented in the earlier
correction section. PostgreSQL uses dedicated disposable databases, never shared/demo
ones. No tests were removed, weakened or bypassed.

This is an integration self-review, not a new separate independent AI review of the merge.
The earlier independent approval covers the pre-integration redesign. Remote latest-head
CI and a separate integration diff review remain required before self-merge. No remote CI
result or push is claimed. F06 favicon serving, F07 rendered desktop/mobile acceptance,
branding/imagery decisions and real-gateway limitations remain as previously documented.


Compared with the final pre-integration review (1275 Python passes, 99 PostgreSQL
cases, 74 JavaScript passes), main adds four Python recovery cases, two PostgreSQL
concurrency cases and 28 JavaScript malformed/saved-order validation cases. No
unexpected test loss or new unexplained skip occurred. No integration regression was
identified by the combined diff review and these checks. Only evidence documents
were edited after the implementation test run; implementation and tests remain at
merge `32d85b4`. The feature branch remains local pending the user's push approval.
