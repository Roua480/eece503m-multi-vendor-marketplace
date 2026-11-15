# Implementation status

This repository is a tested STARTER, not the finished coursework application.
OpenAPI describes the complete planned HTTP surface. `x-status: stub` means the
route returns 501 after permission checks; validation/auth failures can occur first.

## Working foundation

- Flask factories, separate SQLAlchemy metadata/databases, initial Alembic histories.
- Docker Compose, generated local secrets, readiness probes, migrations and demo seed.
- Session login/logout/current-user/CSRF, suspension checks and session-version checking.
- Central configurable RBAC and P1–P4, deny-overrides, unknown-route denial, audit decisions.
- Published catalog API/search, product detail visibility, small Jinja catalog and login page.
- Audit JSON helper, security headers, CSRF, rate-limit wiring, password hashing.
- Canonical signed gateway protocol and strict verification utility; NOT charge persistence.
- Complete planned endpoint specification, owner assignments and internal contracts.
- CI lint/tests/contract checks, PostgreSQL migrations, Compose smoke checks.

## Remaining feature work

| Owner | Not implemented in starter |
| --- | --- |
| Joud | Registration, password update, seller application, Admin bootstrap and operations, Buyer checkout UI |
| Roua | Seller CRUD/publish, seller order views/shipping, transactional inventory service, full Seller UI |
| Abd Rahman | Actual checkout, totals, locking/idempotency, Paid/Failed creation and transaction coordination |
| Mhamad | Coupon creation/quote/preview/redemption, Finance payment list and concurrency enforcement |
| Nour | Actual gateway charge/idempotency, gateway client integration, Buyer history/delivery UI |
| Everyone | Feature tests/docs/threat evidence, concurrency/attack suite, final Swagger UI or Postman demo |

No order is created and no payment is charged by the starter. No stock or coupon
counter is consumed. Admin first-login restrictions are enforced, but bootstrap is
a stub until Joud implements it; the Admin cannot perform other operations meanwhile.
API docs are downloadable and importable into Swagger/Postman; the starter docs page
does not embed Swagger UI. Human approval-free merging is documented; enforcement
depends on repository permissions/settings, not on files alone.

Update this file and each operation's `x-status` when replacing a stub. A feature is
complete only with tests and evidence; never remove a failing test to mark it complete.
