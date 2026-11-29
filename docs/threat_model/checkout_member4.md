> Supporting checkout evidence retained for the agreed v2 PDF appendix.
> The shared threat model and risk register are now in
> [Marketplace Threat Model v2](Marketplace_Threat_Model_v2.pdf), sections 8-12.
> Historical scores/status below do not override that baseline or current test results.

# Threat model: checkout, inventory and order workflow

**Author:** Member 4, Abd Rahman (checkout service and marketplace transaction coordination).
**Scope:** STRIDE for checkout, inventory and the order workflow, one attack tree, the
marketplace side of payment-channel security (shared with Nour), and traceability from
each threat to its control, code and test. Member 6 consolidates this file into the
final security document. IDs `T..` match the register in [SECURITY.md](../SECURITY.md).

Status words used below: **Implemented** = code and automated test exist in this
repository. **Integration** = the coordinator side is done and tested with contract
fakes; the final evidence must be re-run once the owner's real module merges. All
real modules are now merged and the rerun is done (W4, PR #26).

## 1. What is being protected

| Asset | Why it matters | Where it lives |
| --- | --- | --- |
| Order price/total | A buyer must pay exactly the server price minus a legitimate discount | `orders`, computed in `services/checkout.py` |
| Inventory count | The last unit can be sold only once; stock never negative | `products.stock` |
| Coupon counters | Global cap and once-per-buyer must hold under races | `coupons.uses_count`, `coupon_uses` |
| Payment authenticity | Only a verified gateway approval may create a Paid order | `payments`, gateway signature |
| Charge binding | One charge ID belongs to exactly one order | `payments.charge_id UNIQUE` |
| Idempotency records | A retry must never double charge or create a second order | `checkout_attempts (buyer_id, idempotency_key) UNIQUE` |
| Order state | Only Paid/Failed at creation; later only Paid→Shipped→Delivered | `orders.status` + P4 |
| Buyer PII | Shipping address must not leak into logs or other buyers' views | `orders.shipping_address` |
| Audit trail | Payment and state changes must be provable during the demo | JSON lines on stdout |

## 2. Actors and entry points

| Actor | Capability assumed |
| --- | --- |
| Visitor | Can send any HTTP request; has no session |
| Malicious Buyer | Valid session + CSRF token; edits JSON freely (Burp/Postman/curl); can script parallel requests |
| Buyer+Seller | Same as Buyer, but also owns products (self-dealing risk) |
| Network attacker on the gateway link | Can replay or alter messages if the link is not authenticated |
| Faulty/compromised helper | A teammate module that commits early, skips a lock or returns wrong data |

Entry point in scope: `POST /api/checkout` (CSRF + session, Buyer only, P3).
Internal flows: marketplace → its PostgreSQL (row locks) and marketplace → gateway
`POST /api/charges` (bearer token request, HMAC-signed response).

## 3. Checkout data flow and trust boundaries

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser (untrusted)
    participant G as Central policy guard
    participant C as Checkout coordinator
    participant DB as Marketplace DB
    participant PG as Payment gateway (separate DB)
    B->>G: POST /api/checkout {items, address, coupon?, card label, key} + CSRF
    Note over B,G: Trust boundary 1 — only IDs/quantities/text, never prices or status
    G->>DB: load products (unlocked)
    G->>G: RBAC (Buyer) + P3 (published, not own) → audit allow/deny
    G->>C: handler runs only if allowed
    C->>C: strict schema, normalize, request fingerprint
    C->>DB: replay? else INSERT and COMMIT checkout_attempt binding, then lock it
    C->>DB: lock buyer FOR SHARE, products FOR UPDATE (sorted IDs)
    C->>C: re-run authorize(P3) on locked rows, one seller, stock
    C->>DB: subtotal from DB prices, locked coupon quote, discount capped
    C->>PG: charge {label, total, USD, sha256(buyer:key:fingerprint)} + bearer token
    Note over C,PG: Trust boundary 2 — response must be HMAC-verified and bound
    PG-->>C: {payment{...request_hash...}, signature}
    C->>C: verify signature (Nour) + re-check amount/currency/key/hash/charge ID
    C->>DB: Paid: order+items+payment, decrement, redeem / Failed: order+items+payment
    C->>DB: attach attempt → COMMIT (single commit)
    C->>C: audit payment + order_state_change AFTER commit
    C-->>B: 201 order (or 200 replay / 409 / 422 / 403 / 502)
```

## 4. STRIDE analysis

Rating = likelihood × impact before controls (H/M/L); residual = after controls.

| ID | STRIDE | Element | Threat (abuse scenario) | Control | Rating → residual | Status |
| --- | --- | --- | --- | --- | --- | --- |
| T08 | Tampering | Checkout request | Buyer adds `price_cents`, `total_cents`, `discount_cents` or `status:"Paid"` to the JSON | Exact field allowlist; unknown fields → 422; every amount recomputed from DB | H×H → L | Implemented |
| T08 | Tampering | Quantities | `0`, `-1`, `1.5`, `"1"`, `true`, huge numbers to get money back or overflow | `type(q) is int` (bool rejected), 1–1,000,000, ≤ stock, integer cents ≤ 9e12 | H×H → L | Implemented |
| T19 | Tampering | Discount math | Pick a price where float rounding favors the attacker; fixed coupon larger than the cart for a negative total | Integer cents; Decimal ROUND_HALF_UP; discount capped at subtotal; DB check `total = subtotal − discount` | M×M → L | Implemented |
| T20 | Tampering | Cart composition | Mix products of two sellers so one seller is paid for another's goods | Single-seller check on locked rows → 422 | M×M → L | Implemented |
| T03 | Elevation | P3 | Buyer+Seller buys own listing to fake sales; buyer buys a Draft | Guard P3 + **recheck on locked rows** (catches unpublish between gate and lock) | M×M → L | Implemented |
| T09 | Tampering/DoS | Inventory | Two buyers race for the last unit; both pay | Unique key reserved first; lock order buyer `FOR SHARE` → products `FOR UPDATE` sorted → coupon; identity map expired; the coordinator re-checks stock itself; exactly-one decrement verified; DB `stock >= 0` | H×H → L | Integration (Roua) |
| T10 | Tampering | Coupon counters | Two checkouts consume the last coupon use / same buyer uses it twice | Coupon `FOR UPDATE` after products; quote before charge; exactly-one redemption verified; `UNIQUE(coupon_id, buyer_id)` | H×M → L | Integration (Mhamad) |
| T12 | Repudiation/Tampering | Retries | Double-click, retry or script replays the request to double charge | `(buyer, key)` unique row inserted before charging; same fingerprint → same order (200); different → 409; a same-key retry with a recomputed amount is refused by the gateway's stored (key, request hash) → 409, never a second charge | H×H → L | Implemented (coordinator), Integration (Nour) |
| T12 | Tampering | Idempotency scope | Attacker reuses another buyer's key to collide with their order | Key scoped by buyer; gateway key = SHA-256(buyer_id:key) | L×M → L | Implemented |
| T18 | Spoofing | Gateway response | Forged "Approved" or altered amount in transit | HMAC-SHA256 over canonical payment incl. request hash; constant-time compare; coordinator re-checks amount, currency, key, hash, status, protocol | H×H → L | Implemented (coordinator), Integration (Nour) |
| T18 | Spoofing/Tampering | Charge binding | Replay one approval to create a second Paid order | Charge ID must be unseen (`payments.charge_id UNIQUE` + pre-check) → 502 | M×H → L | Implemented |
| T21 | Tampering | Transaction | A helper commits early, so stock is taken before payment or an attempt row survives a failure | One coordinator commit; a `before_commit` hook refuses any helper commit (nothing persists); a helper rollback is detected; refresh + exact-once checks | M×H → L | Implemented |
| T04 | Elevation | Order workflow | Create an order as Shipped/Delivered, or skip states with direct calls | Checkout creates only Paid/Failed; no client status; P4 + DB check for later states | M×H → L | Implemented (creation) |
| T16 | Repudiation | Audit | Buyer disputes a payment; a gateway-tampering attempt goes unseen; or logs leak address/card | `payment` + `order_state_change` after commit; `payment_rejected` (`verification_failed` / `gateway_key_conflict`, server amount) after rollback; IDs and codes only; no address, card label or body | M×M → L | Implemented |
| T15 | DoS | Checkout | Brute-force coupons or flood checkout to hold row locks | 10/min/IP checkout limit; 20/min preview; locks held only for one bounded gateway call | M×M → M | Implemented (limits); residual: in-memory per-process limiter, IP-based |
| T13 | Tampering | Browser session | Cross-site form triggers a checkout | Global CSRF (`X-CSRFToken`), SameSite=Lax session | M×H → L | Implemented (foundation) |
| T07 | Elevation | Account state | Suspended buyer keeps checking out with an old session, or is suspended mid-checkout | Session version check each request; buyer re-read `FOR SHARE` in the transaction, so a suspension after the gate still stops checkout before any charge | M×M → L | Implemented |
| — | Info disclosure | Errors | Stack traces or internal names in 4xx/5xx bodies | Fixed error envelope; generic 502/500 messages | L×M → L | Implemented |

## 5. Attack tree: "Obtain goods without paying the full server price"

```mermaid
flowchart TD
    R["GOAL: goods for less than the server price (OR)"]
    R --> A["1 Change the price the server uses (OR)"]
    R --> B["2 Get a Paid order without a valid approval (OR)"]
    R --> C["3 Get more goods than paid for (OR)"]
    R --> D["4 Abuse discounts (OR)"]
    A --> A1["1.1 Send price/total/discount in JSON — BLOCKED: allowlist 422 (T08)"]
    A --> A2["1.2 Fractional/negative/boolean quantity — BLOCKED: strict int 422 (T08)"]
    A --> A3["1.3 Price edited after pre-check — BLOCKED: locked reload + snapshot (T09)"]
    B --> B1["2.1 Send status Paid — BLOCKED: no such field 422 (T08)"]
    B --> B2["2.2 Forge/alter gateway response (AND: reach link + defeat HMAC) — BLOCKED: HMAC + bindings 502 (T18)"]
    B --> B3["2.3 Replay an old approval onto a new order — BLOCKED: request hash + unique charge ID 502 (T18)"]
    B --> B4["2.4 Use TEST-DECLINE and still get goods — BLOCKED: Failed order, no stock change (T20)"]
    C --> C1["3.1 Race for the last unit (AND: 2 sessions + timing) — BLOCKED: row locks, 409 (T09)"]
    C --> C2["3.2 Replay the request to duplicate the order — BLOCKED: idempotency 200 replay (T12)"]
    C --> C3["3.3 Buy own Draft or own listing — BLOCKED: P3 on locked rows 403 (T03)"]
    D --> D1["4.1 Coupon twice / last use twice (AND: parallel requests) — BLOCKED: coupon lock + unique use 409 (T10)"]
    D --> D2["4.2 Rounding or oversize fixed coupon → negative total — BLOCKED: half-up + cap (T19)"]
    D --> D3["4.3 Brute-force coupon codes — MITIGATED: 20/min preview, 10/min checkout (T15)"]
    D --> D4["4.4 Expired coupon — BLOCKED: validity window in locked quote (T10)"]
```

Text form, for the printed report: the root is an OR of four branches.

1. **Change the price the server uses**: JSON price fields (blocked, 422), malformed
   quantities (blocked, 422), a race with a price edit (blocked: the row is locked, reloaded and the price snapshotted into `order_items`).
2. **Get a Paid order without a real approval**: send a status (blocked), forge or alter
   the response, which needs network access AND the signing key (blocked, 502), replay an
   approval (blocked: request-hash binding and unique charge ID), a declined card
   (it produces a Failed order and stock is unchanged).
3. **Get more goods than paid for**: race for the last unit, which needs two sessions AND
   precise timing (blocked: one wins, the other gets 409 before any charge), replay
   (returns the same order), self-purchase/Draft (403 by P3 rechecked on locked rows).
4. **Abuse discounts**: double use / last use, needing parallel requests (blocked: coupon
   lock and unique use), rounding/negative total (blocked), brute force (rate-limited),
   expired coupon (blocked).

The cheapest remaining path is 4.3 (distributed coupon guessing from many IPs). Coupon
codes should therefore be long random strings for real campaigns. That is noted as residual risk.

## 6. Securing the marketplace ↔ gateway exchange (Nour + Abd Rahman)

Research summary and the decision for this project:

| Practice (industry source) | Our decision | Where |
| --- | --- | --- |
| Authenticate the caller service. Production payment links commonly use mutual TLS, where both sides present certificates ([SC Media](https://www.scworld.com/tech-explainer/service-to-service-authentication-patterns-for-securing-api-and-microservice)) | Server-only bearer token (`GATEWAY_API_TOKEN`) on a private Compose network. mTLS is the documented production upgrade | `gateway/__init__.py`, CONTRACTS.md |
| Sign responses with HMAC-SHA256 over the exact payload, verify with a constant-time comparison ([Python hmac](https://docs.python.org/3/library/hmac.html), [RFC 2104](https://www.rfc-editor.org/info/rfc2104/)) | Canonical JSON (sorted keys, no whitespace) of the whole `payment` object, separate `PAYMENT_SIGNING_KEY`, `hmac.compare_digest` | `shared/payments.py` |
| Webhook providers bind a timestamp into the signature for replay protection ([Paypercut](https://docs.paypercut.io/docs/accept-payments/notifications-webhooks), [Cashfree](https://www.cashfree.com/docs/payments/subscription/webhook-signature)) | Not needed for this synchronous call: the signed payload already binds the per-checkout `idempotency_key` and `request_hash`, and a charge ID can attach to one order only. A replayed response can only "confirm" the same checkout it came from | `verify_result`, `verify_payment_binding`, `payments.charge_id UNIQUE` |
| Idempotency keys: random high-entropy keys, claimed atomically BEFORE doing work, and a reused key with different parameters is rejected ([Stripe](https://docs.stripe.com/idempotency), [OpenReplay](https://blog.openreplay.com/idempotency-api/)) | UUID-class client key; unique INSERT before charging; fingerprint mismatch → 409; gateway key derived per buyer; gateway persists by key + request hash | `services/checkout.py::_reserve`, gateway (Nour) |
| Never trust the client for amounts or payment status ([OWASP Business Logic](https://owasp.org/www-community/vulnerabilities/Business_logic_vulnerability)) | Browser never reports payment; server computes the amount and checks the signed amount equals it | `checkout_input.py`, `verify_payment_binding` |
| Separate keys and keep secrets out of logs/browsers | Auth token ≠ signing key (enforced at startup); audit allowlist excludes secrets | `gateway/__init__.py`, `marketplace/audit.py` |

Optional upgrades to mention in the interview: asymmetric signatures (the gateway holds
an Ed25519 private key and the marketplace only the public key, so a marketplace
compromise cannot mint approvals), HMAC-signing the request as well as the response,
key rotation with a key ID, and TLS/mTLS once traffic leaves the private network.

## 7. Traceability (Member 4 controls)

| Threat | Control | Implementation | Automated test / demo |
| --- | --- | --- | --- |
| T08 | Field allowlist, strict types, server pricing | `marketplace/services/checkout_input.py::parse_checkout_request`; `pricing.py` | `tests/test_checkout.py::test_client_money_status_and_identity_fields_are_rejected`, `::test_quantities_must_be_strict_positive_integers`, `::test_invalid_checkout_fields_are_rejected`; `tests/test_checkout_money_and_input.py` |
| T19 | Half-up rounding, cap at subtotal | `pricing.py::percentage_discount_cents`, `apply_discount` | `test_checkout_money_and_input.py::test_percentage_discount_rounds_half_up_to_the_cent`; `test_checkout.py::test_percentage_coupon_rounds_half_up_and_is_redeemed_once`, `::test_fixed_coupon_never_makes_total_negative` |
| T20 | One seller; decline leaves stock/coupon | `services/checkout.py::_locked_checkout` | `test_checkout.py::test_products_from_two_sellers_are_rejected`, `::test_declined_card_creates_failed_order_and_leaves_stock_and_coupon` |
| T03 | P3 at gate and on locked rows | `policy.py::no_self_purchase`; `checkout.py::_locked_checkout` → `authorize` | `test_checkout.py::test_draft_and_self_purchase_are_denied_by_policy`, `::test_policy_is_rechecked_on_locked_rows` |
| T09 | Sorted row locks, expired identity map, own stock re-check, exact-once decrement | `checkout.py::_locked_checkout`, `_decrement` | `test_checkout_postgres.py::test_two_buyers_racing_for_the_last_unit_produce_one_paid_order`; `test_checkout.py::test_coordinator_rechecks_stock_itself`, `::test_quantity_above_stock_is_a_conflict_without_charge` |
| T10 | Coupon lock order, quote before charge, exact-once redemption | `checkout.py::_quote`, `_redeem` | `test_checkout_postgres.py::test_two_buyers_racing_for_the_last_coupon_use_redeem_it_once`, `::test_one_buyer_two_keys_cannot_use_a_coupon_twice_concurrently`; `test_checkout.py::test_last_coupon_use_cannot_be_redeemed_twice` |
| T12 | Buyer-scoped persisted idempotency; gateway-held charge binding | `checkout.py::_replay`, `_reserve`, `_charge`; `checkout_input.py::request_fingerprint`, `gateway_idempotency_key` | `test_checkout.py::test_same_key_and_payload_replays_without_second_charge`, `::test_same_key_with_different_payload_is_a_conflict`, `::test_idempotency_key_is_scoped_to_the_buyer`, `::test_same_key_retry_after_price_change_is_refused_without_new_charge`; `test_checkout_postgres.py::test_concurrent_retries_with_one_key_create_one_order_and_one_charge` |
| T18 | Verified + bound payment; unique charge ID (pre-check + constraint mapped to 502) | `checkout.py::verify_payment_binding`, `_locked_checkout`; `shared/payments.py::verify_result` | `test_checkout.py::test_unverifiable_gateway_result_never_creates_an_order`, `::test_coordinator_rechecks_payment_bindings`, `::test_a_charge_id_can_be_bound_to_only_one_order`, `::test_typed_payment_results_are_accepted` |
| T21 | Single commit; helper commits refused by `before_commit` hook | `checkout.py::_refuse_helper_commit`, `_in_transaction`, `checkout` | `test_checkout.py::test_helper_that_commits_is_detected_and_no_order_is_created`, `::test_helper_that_swallows_the_refusal_still_aborts_checkout` |
| T16 | Post-commit audit; rejected-payment audit; no PII | `checkout.py::_audit`, `_audit_rejection` | `test_checkout.py::test_approved_checkout_is_paid_at_server_prices_and_audited`, `::test_unverifiable_gateway_result_never_creates_an_order` |
| T15 | 10/min checkout limit | `checkout_routes.py::CHECKOUT_RATE_LIMIT` | `tests/test_http.py::test_checkout_and_coupon_rate_limits_are_independent` |
| T13/T07 | CSRF, session version, Buyer role, in-transaction suspension | Global guard + `_lock_actor` | `test_checkout.py::test_checkout_requires_csrf_login_and_buyer_role`, `::test_suspended_buyer_cannot_check_out`, `::test_buyer_suspended_after_the_gate_is_stopped_inside_the_transaction` |

Live demo against the running stack (after inventory and gateway modules merge):
`python scripts/attack_checkout.py` runs the attacks above and prints PASS/FAIL per case.

## 8. Residual risks and honest limitations

- **Two databases cannot commit atomically.** If the marketplace rolls back after an
  approved charge (an exceptional case: unverifiable response, reused charge ID, a
  helper bug or a database failure), the buyer is charged with no order.
  - The key's request binding is committed before the charge, so it survives the
    rollback (T12/T40 fix, November 25). An unchanged same-key retry resumes it: the
    gateway returns the same stored charge, so the order is created once and nothing is
    charged twice. A changed request under that key gets 409 before the gateway is called.
  - If the price, coupon or stock changed in between, the retry is refused with 409
    (the gateway's stored request hash no longer matches), so a different amount is
    never charged, but the original charge stays without an order.
  - That case needs a reconciliation job or refund, which is out of scope; it is not
    solved automatically.
- **Locks are held during the gateway call** (allowed by CONTRACTS.md since the gateway
  always responds). A slow gateway would reduce throughput; production would add timeouts.
- **Rate limits are in-memory and per IP**, which is valid only for the single-process
  Compose deployment. Many IPs can still guess coupons slowly.
- **Shipping addresses are stored in plaintext** in the marketplace DB (never logged).
- **Idempotency rows never expire.** That is acceptable for coursework; Stripe prunes keys after 24h.
- Concurrency and recovery evidence now runs with ALL real modules, including Nour's
  gateway over HTTP (W4, PR #26): Nour's real-gateway PostgreSQL suite, the Section 2
  scenario `tests/test_w4_real_gateway_postgres.py`, and `scripts/attack_checkout.py`
  (27/27 on a fresh stack). See ACCEPTANCE.md "W4 final verification".
- This appendix keeps the November 17 checkout analysis. The agreed register is
  Marketplace Threat Model v2 (T01–T27, T40–T42); current evidence is in ACCEPTANCE.md.
