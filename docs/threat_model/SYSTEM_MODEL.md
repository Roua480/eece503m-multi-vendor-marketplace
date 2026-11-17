# System elements, flows and trust boundaries

This inventory expands [SECURITY.md](../SECURITY.md). IDs are stable references for
STRIDE/threat/tree evidence, not a request to split Flask into more services.

## Elements

| ID | Type / meaning | Implementation and scope |
| --- | --- | --- |
| E1 | External Visitor client | User-controlled browser; anonymous catalog/auth requests |
| E2 | External Buyer client | Browser/API requests with signed session/CSRF; can also be Seller |
| E3 | External Seller client | Own products/orders; real account retains Buyer; not trusted merely because verified |
| E4 | External Admin client | API-only business role; bootstrap restriction and account operations |
| E5 | External Finance client | API-only coupons/payment reports; seeded accounts |
| E6 | External developer/operator | Local host/environment/startup; not the Admin business role |
| PROC1 | Process: marketplace Flask | `marketplace/__init__.py`; account/catalog/policy/checkout/coupon/order modules in ONE app |
| PROC2 | Process: team-built gateway Flask | `gateway/__init__.py`; own credentials/DB; authenticated charge business handler pending |
| D1 | Store: marketplace PostgreSQL | Users, products, coupons/uses, orders/items, payments, checkout attempts |
| D2 | Store: gateway PostgreSQL | Charge/idempotency schema; actual charge persistence handler pending |
| D3 | Store/sink: container logs | JSON stdout collected by container runtime; current marketplace audit producer, gateway charge events pending |

There is no browser-to-DB flow, no DB-to-DB flow and no external PSP. A database
reply is paired with its process request in bidirectional SQL interactions F06/F09.
DFD boxes for PROC1's logical components do not imply separate network services.

## Flow inventory

HTTP below means the current local setup, not secure deployed transport. HTTPS
with certificate verification is planned for deployed links and remains T23.

| ID | From / to | Data and current protocol | Boundary | Current evidence / completion |
| --- | --- | --- | --- | --- |
| F01 | E1 ↔ PROC1 | Published products/search, login/register, cookie/CSRF setup; HTTP local | TB1/TB2 | Catalog/login/CSRF working; registration stub. Public routes still use the policy module |
| F02 | E2 ↔ PROC1 | Checkout IDs/quantities/address/coupon/test label/key, order responses and delivery; HTTP + session/CSRF | TB1/TB2 | Coordinator integrated into route but adapters pending (501); Buyer order/delivery handlers pending |
| F03 | E3 ↔ PROC1 | Draft/edit/publish, own orders, tracking number; HTTP + session/CSRF | TB1/TB2 | Gate/visibility tests exist; Seller business handlers pending |
| F04 | E4 ↔ PROC1 | Bootstrap email/password, verify/suspend/reactivate IDs; HTTP + session/CSRF | TB1/TB2 | Admin role/reset gate exists; mutations pending; no role-change endpoint |
| F05 | E5 ↔ PROC1 | Coupon definitions and payment summaries; HTTP + session/CSRF | TB1/TB2 | RBAC/DB constraints present; Finance business handlers pending |
| F06 | PROC1 ↔ D1 | Bound SQL/results, ownership/state, locks, money snapshots, counters, transactions, own migrations/seed | TB4 | Models/migrations and coordinator exist; stock/coupon operations tested with fakes; runtime DB least privilege open |
| F07 | PROC1 → PROC2 | Test label, integer amount, USD, scoped idempotency key + server bearer token; HTTP local | TB3 | Gateway token check exists; real `gateway_client.charge_gateway` integration pending |
| F08 | PROC2 → PROC1 | Payment payload + HMAC signature; approved/declined, charge ID, amount/currency/key/hash | TB3 | `shared/payments.py` verifies signature/bindings; coordinator rechecks verified fields; real adapter must connect them |
| F09 | PROC2 ↔ D2 | Charge result, unique key and request hash; PostgreSQL SQL/results + own migrations | TB5 | Separate schema/migration exists; persistence/replay/concurrency logic pending |
| F10 | PROC1 → D3 | Authorization/login JSON and committed checkout summaries or payment rejection codes | TB6 | Policy/audit helpers and coordinator calls exist; Admin/shipping/delivery/coupon calls await owners |
| F11 | PROC2 → D3 | Gateway charge/replay/rejection attribution; no request bodies/secrets | TB6 | Planned event integration; do not infer an implemented gateway audit producer |
| F12 | E6 → PROC1 | Code/image/config, secret injection, marketplace migrations and demo seed; local Docker/process environment | TB7 | Startup scripts and ignored generated secrets; developer/CI artifact provenance and public deployment review remain |
| F13 | E6 → PROC2 | Code/image/config, separate DB token/signing secrets and gateway migrations; local Docker/environment | TB7 | Startup and secret separation present; same lifecycle risks as F12 |

The context diagram groups F12-F13 because E6 configures the whole platform. The
level-1 diagram splits them so nobody assumes that PROC2 has marketplace DB access.
Deployment/build inputs are lifecycle concerns under F12-F13/T24; this is not a
complete model of the software supply chain. Expand that view if later lectures or
the release introduce a registry, CI secret flow, remote host or managed integration.

## Trust boundaries

| ID | What changes | Enforced / unresolved checks |
| --- | --- | --- |
| TB1 | Browser/client execution → server-controlled code/network | Never trust client prices/roles/status; parse/validate, sessions, CSRF, escaping; local HTTP has no transit confidentiality |
| TB2 | Anonymous/account identity → role, owner and workflow permission | Logical boundary in PROC1; DB attributes, RBAC first, P1-P4, suspended/version/reset checks, filtered lists. It applies to public routes too |
| TB3 | Marketplace process → separate gateway service identity/result authority | Bearer request authentication, independent HMAC response key and full binding verification; real adapter and encrypted deployed transport pending |
| TB4 | Marketplace application → stored marketplace data using DB credentials | Bound SQL, constraints and transaction locks; initialization DB user is still a superuser in its own cluster; runtime grant reduction open |
| TB5 | Gateway application → stored gateway data using separate credentials | Own schema/key uniqueness; runtime DB privilege review and charge persistence pending |
| TB6 | App-generated events → operator-controlled log collection/retention/read access | Schemas and safe summaries do not guarantee authenticity after process compromise, completeness, immutability or retention |
| TB7 | Operator/repository/build/config authority → application execution | Do not expose generated secrets or demo credentials; inspect images/dependencies/workflows; host/operator compromise remains stronger than application RBAC |

TB1 and TB2 can overlap at the same endpoint: one describes execution trust, the
other the privilege/ownership decision. Neither is an additional service. TB3 is a
service boundary within the team's system, **not third-party ownership**. Dashed
boxes show major zones; the PROC1 label identifies the internal TB2 privilege check.

## Review rules

Every owner checks their flows against their actual merged code. Add/remove IDs
deliberately, update STRIDE/threat/tree references together, and keep both `.mmd`
and rendered `.svg` artifacts in sync. No new control is considered implemented
because it appears on a diagram. Reference [TEAM_ACTIONS.md](TEAM_ACTIONS.md) before
changing status or accepting residual risk.
