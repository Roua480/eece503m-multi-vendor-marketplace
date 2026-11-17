# Structured STRIDE and privacy analysis

Read the [flow inventory](SYSTEM_MODEL.md) first. S = spoofing; T = tampering;
R = repudiation; I = information disclosure; D = denial of service; E = elevation
of privilege. Questions were applied to **every F01-F13 interaction**, crossings
first, then the processes/stores. Cells reference stable threats rather than
creating duplicates for every flow. A baseline reference is not blanket clearance.

## Existing control baselines and limits

| ID | Baseline / evidence | Limit |
| --- | --- | --- |
| B01 | Custom central guard, YAML grants/P1-P4; policy/matrix/HTTP tests | Owner list filters and correct action mapping must hold in finished handlers |
| B02 | Flask-Login identity + DB session-version/suspension; global CSRF | Admin/password endpoint integration and session-secret handling remain |
| B03 | SQLAlchemy bound queries, model constraints, separate DB schemas | Does not make runtime PostgreSQL superusers least-privileged or prevent a compromised process |
| B04 | Checkout exact inputs/integer cents/Decimal math and snapshots | Coordinator tests use fakes for inventory/coupons/gateway; real integrations pending |
| B05 | HMAC verifier and request/amount/currency/key/hash checks | Signing is not encryption; real adapter and charge persistence pending |
| B06 | Login/preview/checkout limits, request/body/list bounds | In-memory per-process/IP, no fleet-wide DoS or retention guarantee |
| B07 | Escaped catalog Jinja, CSP/security headers and safe error envelopes | Future pages/handlers must preserve these; future stored fields still need validation |
| B08 | Generated ignored secrets, distinct authentication/signing keys, no host DB/gateway port | .env/host/operator access and encrypted deployed links still require review |
| B09 | Audit schemas, IDs/codes, UTC/request IDs, committed checkout events | Application compromise, dropped output, log deletion and retention are not solved |
| B10 | Coordinator locks/idempotency/unique charge + DB usage constraints | PostgreSQL race tests currently exercise contract fakes, not final modules |

## STRIDE per interaction

All cells are reviewed questions. `Bxx / no new` means no additional distinct
threat was identified **under that stated baseline/assumption**, not that tests
proved an entire flow secure. The threat records show partial/open status.

| Flow | S | T | R | I | D | E |
| --- | --- | --- | --- | --- | --- | --- |
| F01 visitor/auth/catalog | T07,T15: takeover | T14: injected content; B07 | T16: attribution gaps | T01,T14,T25: draft/errors/PII | T15,T26: request floods | T05,T06,T17: role/registration abuse |
| F02 Buyer checkout/orders | T07,T23: stolen identity | T08,T09,T10,T12,T18,T19,T20,T21 | T12,T16: charge/action dispute | T01,T14,T25: another order/address | T15,T26: locks/resources | T03,T04,T05,T06: self/owner/state bypass |
| F03 Seller products/orders | T07,T23: account takeover | T04,T09,T14: status/stock/content | T16: missing ship/edit evidence | T01,T25: competitor data | T26: expensive/flooded requests | T01,T02,T04,T06: foreign/unverified actions |
| F04 Admin API | T07,T17,T23: default/stolen Admin | T06,T17: wrong target/role flags | T16: unrecorded verify/suspend | T14,T25: excessive account data | T26: abusive suspension/requests | T05,T17: reset/separation bypass |
| F05 Finance API | T07,T23: stolen staff session | T10,T19: malformed coupon | T16: missing coupon evidence | T25: excess payment detail | T15,T26: preview/report growth | T05,T17: Buyer/Admin gaining Finance rights |
| F06 marketplace SQL/results | T22,T23: misuse DB identity | T09,T10,T12,T19,T21: race/partial write | T16,T22: weak DB/operator attribution | T22,T25: excessive DB read | T26: pools/locks/storage | T22: overprivileged DB account |
| F07 charge request | T23: stolen bearer or impersonation | T08,T18,T23: wrong upstream amount/plaintext | T12,T16: unbound or unlogged charge | T23: bearer/metadata leak | T26: valid-call floods; A02 response assumption | B05 / no new: charge-only interface; no refund capability |
| F08 payment response | T11,T18,T23: counterfeit result | T11,T12,T18: amount/key/hash substitution | T16: missing charge/rejection evidence | T14,T23: secret/error exposure | T26: malformed output/processing; A02 | T11,T18: false Paid authority |
| F09 gateway SQL/results | T22,T23: leaked gateway DB identity | T12,T18: duplicate/rebound charge | T16: missing persistent charge attribution | T22,T25: DB/payment metadata read | T26: unbounded keys/storage | T22: gateway runtime DB superuser |
| F10 marketplace audit | T16: app can fabricate attribution if compromised | T16: alter/drop/delete evidence | T16: missing owner event calls | T16,T25: secrets/linkable IDs | T26: log flooding/disk | T16: operator/sink access not application RBAC |
| F11 gateway audit | T16: untrusted producer identity | T16: omit/fabricate charge events | T16: producer integration pending | T23,T25: key/payment metadata logs | T26: event volume | T16: writer/read/retention policy open |
| F12 marketplace lifecycle | T23,T24: compromised operator/artifact | T17,T23,T24: seed/config/code changes | T16,T24: weak change provenance | T23,T25: secret/env/backup exposure | T24,T26: broken image/storage | T22,T23,T24: host/runtime privilege abuse |
| F13 gateway lifecycle | T23,T24: operator/artifact impersonation | T12,T23,T24: replay schema/signing changes | T16,T24: missing provenance | T23: gateway key/DB env exposure | T24,T26: broken build/DB/storage | T22,T23,T24: excessive runtime privileges |

### Process and store cross-check

| Element | Additional question / result |
| --- | --- |
| PROC1 | Can a new handler bypass the guard, trust request attributes, or choose the wrong action? T05/T06; global deny is implemented, future semantic route mapping/list filtering still reviewed. Can helpers partially commit? T21 coordinator tested, not malicious-code isolation. |
| PROC2 | Is `VerifiedPayment` actually produced only after signature verification, and can one key create two charges? T11/T12/T18; handler/client persistence missing, not closed by a TypedDict. |
| D1 | Could a compromised runtime read/drop all tables or retain personal data indefinitely? T22/T25. Current CHECK/UNIQUE constraints are not database-role isolation. |
| D2 | Can replay records be rewritten/duplicated/deleted? T12/T18/T22/T26; schema exists but complete handler/retention controls do not. |
| D3 | Can a privileged actor rewrite/delete logs or correlate an account's activity? T16/T25/T26. IDs are pseudonymous/linkable, not automatically anonymous; no immutable sink is asserted. |

## LINDDUN privacy pass

Applied to AS01/AS06, F01-F06/F08-F11 and D1-D3. These are privacy design questions,
not a legal opinion or an assertion that a particular jurisdiction's law applies.
The project has addresses/contact data; it has no courier location history.

| Type | Marketplace finding | Decision/evidence needed / owner |
| --- | --- | --- |
| Linking | User/order/charge IDs and request timing can correlate purchases across logs and records (T25) | Restrict log/report access and justify retained identifiers; Zakaria/Mhamad/Nour |
| Identifying | Names/email/phone/address identify a Buyer; pseudonymous log IDs may be reidentified using D1 (T25) | Keep unrelated profile fields out of Seller/Finance responses; Joud/Roua/Mhamad |
| Non-repudiation | Payment/order evidence is necessary for coursework audit, but retaining attributed activity also affects privacy (T16/T25) | Document purpose/access/retention; do not claim that "more logs" alone is always better; Zakaria/all |
| Detecting | A response difference or exposed list may reveal that another account/order exists (T01/T25) | Uniform safe denial where appropriate, owner-filtered lists and final feature tests; Joud/Roua/Nour |
| Data disclosure | Shipping addresses/payment metadata retained or returned beyond the recipient's need (T25) | Explicit response allowlists and retention/disposal decisions; all feature owners |
| Unawareness / unintervenability | No documented account/history/log retention or correction/disposal practice (T25) | Decide and describe the coursework data lifecycle; do not silently add new product APIs; Joud/Zakaria |
| Non-compliance | Privacy promises, access restrictions and actual stored/exported data could disagree (T25) | Review commitments/assignment and applicable obligations before claiming compliance; owner team |

No privacy risk is marked accepted simply because it is not a classic injection or
authorization bug. Use synthetic personal data in demos/tests and do not commit DB
copies, addresses, credentials, raw requests or real user activity as model evidence.

## Class-topic cross-check

The lecture recommends a relevant OWASP Top 10 cross-check after structured analysis.
This table maps topics without claiming a comprehensive certification or inventing
controls from Lecture 2.

| Topic | Threats / remaining work |
| --- | --- |
| Broken access control | T01-T06,T17; real list/writer integrations and action mapping |
| Security configuration / least privilege | T17,T22,T23; runtime DB roles, defaults, deployed transport |
| Software supply chain | T24; pinned actions/dependencies are partial evidence, images/update provenance remain |
| Cryptographic failures | T11,T18,T23; HMAC is present, live verification/TLS/key handling remain |
| Injection | T14; existing bound SQL/escaping, review all future fields/pages |
| Insecure design / business logic | T08-T12,T19-T21,T27; real adapters and concurrency, explicit residual decisions |
| Authentication | T06,T07,T15,T17,T23; account handlers, suspension/password/bootstrap integration |
| Software/data integrity | T11,T12,T18,T21,T24; result/transaction/artifact binding |
| Logging and alerting | T16,T26; event integration, access/retention/visibility, no immutable evidence claim |
| Exceptional conditions | T05,T18,T20,T21; fail-closed/rollback tests, known cross-DB crash gap; A02 excludes network-timeout handling |

New technologies or features require another pass. Do not copy Forkful's specific
controls (GPS checks, refund approvers, MFA, hosted card fields) into our requirements
without a separate team decision and scope change.
