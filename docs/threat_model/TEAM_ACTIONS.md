# Team completion and review checklist

The shared model is prepared now so features can be built against it. This PR changes
documentation only. It does not implement proposed fixes or replace any member's
feature report. Model review is asynchronous in ordinary PRs; no mandatory human
approval gate or additional meeting is imposed.

## Everyone, before and during their next feature PR

1. Read [SECURITY.md](../SECURITY.md), your Fxx interactions and Txx records.
2. Confirm/correct what data you actually read/write/send, the protocol and boundary,
   and whether the drawn path is present, a fake-backed contract, or still planned.
3. Implement your assigned controls in your own feature. Keep custom policy,
   checkout and coupon business rules as project code; use supporting libraries as allowed.
4. Add actual code/test references and reproducible negative scenarios. Identify
   unit, gate/sentinel, contract-fake, PostgreSQL and real end-to-end evidence separately.
5. Re-run integrated attacks with real modules before claiming a threat closed.
6. Update model/flow/tree/privacy/assumption references when behavior changes. Record
   proposed versus agreed residual decisions; never silently accept an open risk.

## Named responsibilities

| Member | What is already credited | What remains |
| --- | --- | --- |
| Joud | Session/login foundation, CSRF/version/reset gates and seed defaults are in the shared starter | Finish registration/password/seller application/Admin bootstrap/verify/suspend/reactivate and Buyer checkout UI. Confirm F01/F04/F12, T06,T07,T13,T15,T17,T23,T25. Prove role allowlists, both-default replacement, old-session revocation, safe account fields and Admin event calls. Decide how demo defaults are isolated from any public deployment. |
| Zakaria | Policy/audit module and gate/matrix/PG refresh evidence; shared lecture-based model, diagrams, trees and current traceability | Coordinate corrections, map new routes/actions, validate owner-filtered lists and fresh/locked checks after integration. Confirm F10/T05/T16, lead T22-T26 platform/log/privacy decisions without changing owners' schemas unilaterally. Finalize evidence, diagrams and combined security deliverable. |
| Roua | Catalog foundation and policy gates; checkout relies on contracted inventory adapter | Implement real inventory loader/decrement and seller edit locks, product/Seller pages, publication, own-order views/shipping. Confirm F03/F06, T01-T04,T09,T14,T20,T21,T25. Re-run last-unit races with the real module and compatible stock editor; prove tracking/state/ownership and ship audit after commit. |
| Abd Rahman | Merged checkout coordinator/parser/pricing/route, fake-backed tests/PG races, rejection/committed audit and unchanged `checkout_member4.md` | Integrate real Roua/Mhamad/Nour modules without helper commits; re-run all live/final concurrency, binding, decline, retry and snapshot tests. Confirm F02/F06-F08, T03,T08-T12,T18-T21,T26. Keep cross-DB crash/reconciliation limitations explicit; add final real evidence rather than repeating fake results. |
| Mhamad | Coupon schema/usage constraints, money utilities and coordinator fake contracts exist | Implement Finance coupon creation/payment reports, real quote/preview/redemption with dates/caps/once-per-Buyer and shared transaction. Confirm F05/F06, T10,T15,T19,T20,T25,T27. Add UTC boundary/discount/cap/parallel/buyer tests, minimal Finance output and safe events; resolve multi-account residual proposal with Joud. |
| Nour | Separate gateway/schema, bearer guard, signed protocol/verification utility exist | Implement persistent charge/idempotency/concurrency, real `gateway_client` verifier integration and F11 charge audit; finish Buyer orders/delivery. Confirm F07-F09/F11/F13, T01,T04,T11,T12,T16,T18,T22,T23,T25. Prove exact labels, altered signed binding rejection, one persistent charge under retry, owned lists/delivery and committed audit. |

Shared-model coordination follows OWNERSHIP.md: Zakaria consolidates with each feature
owner, including Nour's payment/Buyer evidence. The checkout contribution is preserved
unchanged. Confirm final submission formatting responsibilities asynchronously rather
than making them a code-merge blocker.

## Open shared decisions and release actions

| Item | Current finding | Owner / next step |
| --- | --- | --- |
| T22 runtime DB roles | Compose uses per-cluster initialization superusers as app users | Zakaria/Nour with Abd Rahman: propose migration-vs-runtime grants, validate on isolated DBs; no migration/grant edits in this documentation PR |
| T23 transport and secrets | HTTP local, no encrypted deployed link/rotation proof; shared HMAC secrecy matters | Zakaria/Nour/Joud: choose the actual deployment boundary, configure/verify TLS if deployed, restrict/rotate secrets and remove demo-default exposure |
| T16/T26 logs | Schema-safe stdout is neither immutable nor capacity-managed evidence | Zakaria with producers/operator: define writer/reader access, retention/capacity and failure visibility; maintain required event coverage |
| T24 artifacts | Pinned dependency/action versions; mutable image tags and no completed provenance review | Zakaria/all: bounded dependency/image/workflow review, document chosen update/scan/provenance checks |
| T25 privacy | No full response minimization/retention/disposal decision | Feature owners: justify fields/access, keep synthetic demos, document lifecycle rather than inventing new required APIs |
| T27 identity/discount abuse | Per-Buyer rule does not equal per-person enforcement | Mhamad/Joud/team: confirm residual decision or deliberate scope change; proposed acceptance is not an approval |
| Course risk method | Lecture 1 ends before detailed rating/response/proof | All: align provisional priorities and final decision records with Lecture 2 when supplied |

## Evidence hand-in format

For each owned Txx: **attacker + concrete request/sequence → expected safe outcome →
control code → actual test command/name → evidence layer/result → remaining limit**.
Do not attach secrets, raw addresses, full DB dumps or real customer activity.
In a PR description, explicitly list the flows/threats changed and what still cannot
be demonstrated until another module lands.

Example for Nour/Abd Rahman: real gateway declines TEST-DECLINE; real checkout returns
Failed; stock and coupon remain unchanged; exact retry returns the same order/charge;
the named integrated test checks committed D1 and persistent D2 records. The existing
fake test is useful preliminary evidence but does not satisfy this final hand-in.

## Final integration review

After all real modules are merged: run the existing tests on dedicated PostgreSQL,
rerun each owner's attacks end-to-end, rehearse a clean start/seed and inspect actual
logs. Confirm every diagram still matches the running system, every threat has a
reasoned decision and evidence, and privacy/assumption/platform gaps are explicit.
Compile one security document for submission from the shared model plus referenced
member reports; Markdown sources and rendered diagrams are the editable working set.
Do not label the current model a completed live security assessment.

## Message for the group

> I prepared the shared threat model based on the lecture, with data-flow diagrams,
> trust boundaries, STRIDE, attack trees, abuse cases and links to our current tests.
> It preserves the checkout work already merged. No application code was changed.
> Please read docs/SECURITY.md and docs/threat_model/TEAM_ACTIONS.md, check your own
> flows/threats, and update their controls and code/test evidence in your feature PRs.
> Keep fake-backed and pending integration evidence clearly labelled. I will coordinate
> the combined document; everyone remains responsible for their own feature's security.
