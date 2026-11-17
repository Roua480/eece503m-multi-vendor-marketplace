# Attack trees and abuse cases

The lecture recommends choosing trees by **asset + attacker = goal**, especially
money, personal data and abuse of legitimate features. These four shared trees
cover the highest-value paths in this scoped release; they are not a claim that
every possible attacker goal has been enumerated. Availability/supply-chain/privacy
questions also appear in [STRIDE](STRIDE_PRIVACY.md) and the [register](THREATS.md).

## Notation and evidence

An **OR** node succeeds if any child succeeds. An **AND** node requires every child.
The word in a branching node defines the relationship of its children. Leaves name
threat IDs or an attacker capability; arrows do not mean a business data flow.
Unlike a DFD, an attack tree intentionally models attacker reasoning, not processes.
Branches describe ways to defeat a control, not claims that a known exploit already
exists. "Tested" always refers to the evidence layer in the register. Nothing is
labelled globally blocked while real integration is pending.

## AT1 Goods without the correct payment

Actor TA02/TA06; assets AS03/AS04; F02/F06-F09. Editing input, forging approval,
or replaying a charge are OR alternatives. Reuse needs a genuine Approved result
AND a successful replay path. Identical-request replay requires bypassing persisted
idempotency AND charge uniqueness; a different-request substitution instead requires
bypassing request binding AND charge uniqueness. Those two paths are OR alternatives.

![Payment attack tree](diagrams/attack-payment.svg)

[Editable source](diagrams/attack-payment.mmd). T08/T19 input/math/coordinator tests
exist; T10 eligibility and T11/T12/T18 real gateway/coupon paths still need adapters.
No stolen-card/chargeback/refund branch is borrowed from the lecture's real PSP.

## AT2 Another buyer's private order data

Actors TA01-TA05/TA07-TA08; assets AS01/AS02/AS06. Direct ID/list abuse, victim
identity takeover and out-of-band DB/log disclosure are separate OR paths.

![Private data attack tree](diagrams/attack-data.svg)

[Editable source](diagrams/attack-data.mmd). P1 fixes several direct-access leaves,
but does not stop a DB superuser, log reader or leaked signing secret. Link this
tree to the privacy review, not just endpoint authorization tests.

## AT3 Stock or coupon entitlement beyond its limits

Actors TA02/TA03; assets AS03/AS04; F02/F03/F05/F06. A last-unit race needs
competing requests **and** an insufficient locking/update mechanism. Coupon race,
same-Buyer reuse and per-person multi-account farming are distinct alternatives.

![Stock and coupon attack tree](diagrams/attack-limits.svg)

[Editable source](diagrams/attack-limits.mmd). Current PostgreSQL coordinator races
use fake inventory/coupon/gateway adapters. T27 is a proposed business-risk decision,
not an assignment requirement to add identity verification.

## AT4 Unauthorized or abusive product/order actions

Actors TA02-TA05; assets AS05/AS06; F01-F06. Attribute spoofing, a route/policy
bypass, stale state or account-administration misuse are alternative paths. The
administrative path requires an Admin session **and** use of its powerful allowed
operations. Correct RBAC does not prove that every permitted staff action is honest.

![Privilege and workflow attack tree](diagrams/attack-privilege.svg)

[Editable source](diagrams/attack-privilege.mmd). Keep Admin/Finance separate. Do not
invent refund approval, GPS or KYC controls from Forkful to solve this coursework tree.

## Shared leaves and follow-up value

| Shared threat/control | Trees | Why useful / limitation |
| --- | --- | --- |
| T05/T06 central role/attribute checks | AT2, AT4; supports AT1/AT3 actor checks | High-leverage core, but still needs semantic route mapping and owner-filtered lists |
| T12/T18 charge/request/unique binding | AT1, AT3 | One genuine charge must not satisfy a second order; real gateway persistence pending |
| T09/T10/T21 transaction discipline | AT1, AT3 | Prevents valid requests combining into invalid outcomes; real adapters must obey the same session |
| T07/T17/T23 account/config protection | AT2, AT4; protects AT1 input authority | Sessions/keys/defaults are upstream of many downstream permissions |
| T16/T25 evidence and minimization | AT2, AT4; supports all investigations | Attribution and privacy both matter; safe IDs are not immutable or anonymous logs |

## Abuse cases and acceptance criteria

IDs AC01-AC10 below are misuse-story IDs, not the `Axx` implementation backlog
in [ACCEPTANCE.md](../ACCEPTANCE.md). These define proposed feature acceptance;
the evidence column explicitly distinguishes existing tests from pending integration.

| ID | User feature → abuse story | Acceptance criterion | Threats / evidence / owner |
| --- | --- | --- | --- |
| AC01 | Register/login → I submit roles or reuse an old suspended session to gain staff access | Registration accepts only Buyer input; revoked session fails before a privileged action | T06,T07,T17; core session/gate tests exist, account endpoint integration pending; Joud/Zakaria |
| AC02 | View orders → I swap IDs or enumerate lists for another Buyer's address | Foreign detail denies without revealing private data; every list contains only entitled rows | T01,T25; DB gate tests exist, real list/serialization tests pending; Roua/Nour |
| AC03 | Publish product → I claim Verified in JSON or edit another seller's listing | Server checks current verification AND stored owner; only Draft creation until verified publication | T02,T06; gate tests exist, real creation/publication tests pending; Roua |
| AC04 | Checkout → I submit a price/status, bad quantity or my own listing | Reject client monetary/status fields and invalid quantities; P3 rejects self-purchase on locked fresh rows | T03,T08; parser/coordinator/gate tests exist; final inventory integration pending; Abd Rahman/Roua |
| AC05 | Apply coupon → I redeem the last use in parallel or reuse it with a new checkout key | At most one eligible redemption; global cap and once-per-Buyer hold; dates use the contracted UTC interval | T10,T12; fake-backed PG tests exist; real coupon tests pending; Mhamad/Abd Rahman |
| AC06 | Buy final item → I race another Buyer or a seller's stock edit | At most one Paid purchase of that unit; stock never negative; no paid-but-unfulfilled race | T09,T21; fake-backed PG tests exist; real inventory/editor integration pending; Roua/Abd Rahman |
| AC07 | Pay → I alter/replay approval or reuse an idempotency key with a different body | Signature/bindings verify before Paid; altered key payload gives 409; identical retry returns same order/charge | T11,T12,T18; verifier/coordinator tests exist; real gateway persistence/client/HTTP tests pending; Nour/Abd Rahman |
| AC08 | Declined checkout → I still obtain stock/coupon effects or replay to get another charge | Failed order recorded; stock/coupon unchanged; same retry replays Failed without another charge | T20; fake-backed tests exist; real adapter execution pending; Abd Rahman/Mhamad/Roua/Nour |
| AC09 | Ship/confirm delivery → I skip or repeat a transition or act on another owner's order | Only own Paid→Shipped with tracking, own Shipped→Delivered; direct/repeated calls deny atomically | T01,T04; gate/fresh-state tests exist; real writer tests pending; Roua/Nour |
| AC10 | Audit/report → I hide an Admin/payment action or place an address/token in logs | Required event fields/correlation exist; no raw sensitive body; committed/rejected outcomes visible; sink access/retention explicit | T16,T25,T26; schemas/coordinator events tested, other producers/operations pending; Zakaria/all |

Owners add one or two misuse stories for any new money/identity/personal-data story
that is not represented here. New tree leaves may reveal a missing attacker, asset,
assumption or threat. Update those inventories together rather than copying a leaf
into the register without tracing it back to the system.
