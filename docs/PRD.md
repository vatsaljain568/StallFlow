# StallFlow — Product Requirements and User Flows

Version 1.2 | Team Cold Start | Scope frozen 17 December 2026 | Clarified 17 December 2026

## 1. Product and scope

StallFlow is an event operations platform for winter fairs, festive markets, college festivals and exhibitions. Its central user moment is a vendor arriving at a venue in the cold with equipment to unload, limited time before opening, and no clear plan. The differentiator is mathematical resource scheduling and dynamic disruption recovery. Four product modules:

1. Venue Builder: configure the physical venue, stalls and resources.
2. Stall Allocation: compatible standard allocation and optional premium bidding.
3. Logistics Engine: initial scheduling, live operations and versioned rescheduling.
4. Vendor Assistance: volunteer assignments and support requests during the event.

Objectives: reduce vendor waiting and late stall readiness; remove allocation conflicts; coordinate helpers; recover from disruptions without excessive changes; demonstrate measurable outcomes in reproducible simulations. Customer demand and field performance remain to be validated.

## 2. Roles and permissions

| Actor | Access | Responsibilities |
|---|---|---|
| Organiser | Cognito User Pool | Own events; configure geometry, resources and vendors; manage auctions, allocation, plan publication, live operations and support. |
| Vendor | Expiring event-specific invite exchanged for scoped session | Accept invitation, submit requirements, select standard or bid, see own assignments, report ETA/check-in/readiness, acknowledge updates, request help. |
| Volunteer | Separate event-specific invite/session | Manage own availability and assigned support tasks; see necessary vendor/stall details only. Organiser can act manually for this role. |
| Public | Unauthenticated | Public information or isolated synthetic demo only; no real event access. |

No cross-event data access. Vendors cannot assign bays, helpers, or other vendors; volunteers cannot change auctions, schedules or event settings.

## 3. Current assumptions

- Organiser supplies a usable venue schematic, dimensions, entrances/exits, utility availability and resource information. It is not a certified site survey or safety plan.
- Stall sizes, utility requirements, category restrictions and bay/vehicle compatibility vary. One active stall per vendor and one vendor per stall in MVP.
- Vendors register before allocation; they provide estimates for arrival, unload duration, setup duration and required helpers.
- Each bay serves one vehicle or hand-carry unload at a time; `HAND_CARRY` vendors need a bay like any other vendor. Transfer from bay to stall is included in setup duration; no detailed navigation or GPS/IoT tracking.
- Helpers are named people with shifts, active status and current assignments. A volunteer cannot overlap work; zone contact designation does not permanently reserve their time.
- Organiser/staff confirms actual bay use and release. Manual check-ins and status updates, with internet access and periodic refresh.
- Setup start, load-in cutoff and public opening are configurable. Late unloading after cutoff/opening is not automatically authorised.
- Base fee and optional premium bid use integer INR paise; money is simulated for the hackathon. No real collection, payment gateway or automatic phone calls.
- In-app updates and privately shared links are sufficient; no mandatory external messaging API.
- Significant operational changes need organiser approval; physical emergencies require on-site escalation.
- Aim at a synthetic benchmark of ~60 vendors, 3 bays and 8 helpers; not a promised production capacity.
- No post-event dismantling/reverse logistics, visitor marketplace, ticketing, native app or enterprise billing.

## 4. Event stages

DRAFT → ONBOARDING → ALLOCATION_FINALIZED → SETUP_ACTIVE → OPEN → CLOSED.

| Stage | Permitted work and conditions |
|---|---|
| DRAFT | Create/edit event and resources; draft, validate and optionally publish venue. |
| ONBOARDING | Publish venue, invite/confirm vendors, collect requirements, run optional auction. |
| ALLOCATION_FINALIZED | All included confirmed vendors have compatible committed stalls; unresolved ones explicitly excluded with reason. Freeze geometry/allocation; generate and publish plan. |
| SETUP_ACTIVE | Requires initial published schedule; actual arrival, unloading, setup and disruption management. |
| OPEN | Record actual opening; during-event vendor assistance. Do not automatically schedule new unloading. |
| CLOSED | Archive actuals and analytics; no new operational mutations. |

Owner explicitly advances stages. Time cutoffs apply even if stage is not advanced on time. Auction and schedule publication are independent state machines. Reject backwards/invalid transitions. Any exceptional correction requires owner action and audit reason.

| Transition | Prerequisites |
|---|---|
| DRAFT → ONBOARDING | Valid event fields. |
| ONBOARDING → ALLOCATION_FINALIZED | Only through allocation finalisation: published venue and every confirmed vendor allocated or excluded. |
| ALLOCATION_FINALIZED → SETUP_ACTIVE | A published schedule exists. |
| SETUP_ACTIVE → OPEN | Owner action. Unfinished vendors stay visible as exceptions. Already called or unloading operations may be finished or retracted; no new calls. |
| OPEN → CLOSED | No called or in-progress unloading and no in-progress assistance (resolve or requeue it first). Open or assigned requests are cancelled with an audit reason. |

The venue may be published in DRAFT or ONBOARDING, and republished until allocation is finalised unless an auction is open or has unreleased reservations. Vendors are added in DRAFT or ONBOARDING; volunteers may be added until CLOSED. Invitations are issued or reissued from ONBOARDING until CLOSED. There is no backwards transition or un-finalise; after finalisation only the per-vendor corrections in section 9 are allowed.

## 5. Organiser user flow and features

### O1. Authentication and events (P0)

- Sign up/sign in with Cognito, list owned events, create/edit event, view past events.
- Fields: name, location text, timezone (default Asia/Kolkata), setup start, load-in cutoff (default opening), opening, intended end, standard fee, arrival buffer (e.g. 5 minutes).
- Validate setup start < cutoff <= opening < end. Track actual opening separately from planned opening.

### O2. Drag-and-drop venue configuration (P0)

- Create arbitrary rectangular venue geometry by adding, moving, resizing and optionally rotating elements. Store coordinates/dimensions in real-world metres. Core add/move/resize/delete; reuse templates and advanced rotation are P1.
- Elements: stall, loading bay, entrance, exit, waiting area, food court, volunteer HQ, walkway/obstacle where required.
- Stall: unique code, length/width, electricity/water, permitted categories, standard/premium/reserved class, zone and optional bid minimum.
- Bay: unique code, length/width, eligible vehicle types (including `HAND_CARRY`), zone, optional operating window and active status (set in the venue builder). A blank window follows the event's setup start and load-in cutoff; the organiser can change bay hours during the event without altering geometry.
- Zones are created by the organiser; layout elements reference them. Each zone may name one primary volunteer and any number of general volunteers.
- Stalls, bays, entrances, exits, food courts, volunteer HQ, waiting areas and obstacles may not overlap one another (touching edges is allowed). Walkways may overlap other walkways, entrances, exits and waiting areas only.
- Geometry version: draft, validate, publish. A draft with geometric problems is saved and returns its issues; publication is blocked until they are fixed. Check bounds, positive dimensions, illegal overlaps and unique identifiers/codes; organiser verifies access and safety. No automatic route planning or safety certification.
- Reuse published geometry for vendor stall selection, bidding, allocation and live operations. Freeze after allocation; use closures/disruptions for runtime changes rather than altering physical geometry.
- Server validates and persists the geometry independent of the external frontend.

### O3. Vendor and volunteer management (P0)

- Add vendors manually; CSV import P1. Track business/contact/category, required width/length, utilities, vehicle type, ETA/earliest availability, unloading/setup durations, helper count and notes. Only business name and category are needed to create a vendor; the organiser or vendor completes the rest, and a vendor with incomplete requirements is reported as unmatched. Business name, category and requirements can be edited until allocation is finalised; contact details and notes until the event closes. Volunteer name, phone, shift and zone are editable by the organiser.
- Generate unique revocable invitations; share privately. Track acceptance/decline, update requirements before allocation, cancel participation with reason.
- Add named volunteers; specify shift start/end, active status, zone, optional contact number with permission. Issue volunteer invitation; identify the primary and general zone helpers. Maintain no overlapping active assignments.

### O4. Premium stall bidding (P1; locked product module)

- Designate premium/reserved stalls, set standard base fee, initial minimum premium bid per stall, bid increment, auction opening/closing time and winner-confirmation deadline.
- Auction only operates on published venue and confirmed/compatible vendors. Maintain suitable standard capacity so bidding stays optional; flag shortages.
- Monitor anonymised current leaders/activity and simulated potential versus confirmed revenue.
- At close, reserve each eligible highest bidder's stall pending confirmation. Close automatically when worker runs or explicitly after deadline; API rejects late bids regardless of worker delay.
- Organiser confirms reservations or releases them; unclaimed premium stalls can return to standard allocation. No money collected. If auction disabled, proceed with standard assignment.

### O5. Final stall allocation (P0)

- Preserve confirmed premium assignments. The organiser may pin a compatible vendor to a standard or reserved stall before preview; reserved stalls are assigned only by pin. Premium stalls with no confirmed winner join the standard pool once the auction is disabled, cancelled or closed.
- Match remaining confirmed vendors to available standard/returned stalls with compatibility constraints (size/orientation, utility, category). Use maximum matching with seeded random tie-breaking among equally good assignments.
- Preview assignments and unmatched vendors; organiser adjusts capacity or requirements, or explicitly excludes vendor with reason. No silent dropping. Commit atomically and freeze geometry/allocations.
- Standard assignment means no premium supplement. Premium winners do not get special unloading priority merely because they paid more.

### O6. Initial schedule (P0)

- Generate a candidate with final stalls, ETA/earliest arrival, compatible bays, load-in window, unloading duration, helper shifts and setup duration.
- Return recommended arrival, bay, unloading interval, helper reservation/count, projected ready time and on-time/late/unassigned classification; include unresolved reasons.
- Review before publish, optionally change assignments via a validated manual proposal. Publishing is transactional and version-checked. Notify affected vendors and expose individual instructions.

### O7. Live setup and readiness (P0)

- Monitor queue, actual arrival, bays, helper availability, setup and projected/actual readiness.
- Call a checked-in vendor only into an active, free, compatible bay with available helpers and permitted load-in window.
- Confirm actual unloading start/finish and release occupied resources; vendor reports ready after unloading. Owner records corrections with reason: recorded check-in, unload and ready times can be corrected with the old value audited.
- Monitor actuals separately from projected values; stale instructions should never create authorisations for invalid assignments.

### O8. Dynamic disruption management (P0)

- Handle early/late ETA or check-in, cancellation/no-show, bay closure/reopening, volunteer shortage, unload overrun, adjusted opening/load-in times and corrected duration.
- Record new state. When the change is material (next point), mark invalid instructions stale and enqueue a revised proposal automatically from the current planning revision. The disruption responses in section 9 follow the same rule.
- A published assignment stays usable while it remains feasible against live state. It becomes stale, and a replan is queued, only when it can no longer be carried out, its unload start or ready time slips by more than the threshold (default 10 minutes), it would change from on time to late, or newly freed capacity or a late arrival could schedule an unassigned vendor. On-plan check-ins, calls, starts and finishes do not trigger a replan. The organiser can request one at any time.
- Lock started/completed operations; protect already-called assignments until owner retracts them. Mid-unload bay closure triggers explicit on-site intervention; never assume a vehicle was moved.
- Present before/after assignments, reasons, impact, shifted vendors, risk/unresolved items. Owner approves candidate and publishes atomically; stale proposals rejected and recomputed.
- Old plan remains historical, and unaffected safe instructions remain usable. Notify affected vendors after publication and record acknowledgement.

### O9. In-event vendor assistance (P0 backend)

- At opening assign named zone volunteers (groups of stalls, with a primary and general volunteers), not a guaranteed dedicated helper per vendor.
- Assignment is organiser-triggered (manual or auto-assign). Requests that cannot be served stay visibly queued; the organiser is alerted when a volunteer becomes free. There is no automatic background assignment.
- View all requests and monitor pending/assigned/in-progress/resolved state. Categories: electricity, water, equipment, supplies, additional staff, general assistance; fields: vendor/stall, description, priority, helper count.
- Assign/reassign idle active volunteers; serve the entire requested count when available or explicitly show waiting. Do not double-book. An unavailable helper already working requires confirmed release before reassignment.
- Request escalation (the organiser can change priority or helper count, with a reason), append-only notes, actual resolution and timestamps; organiser can manually act for volunteers with an audit reason.
- Show authorised, consented volunteer contact information where configured. No automated telephony. Physical safety concerns are escalated to on-site personnel.

### O10. Analytics and event archive (P0)

- Vendor counts by lifecycle, predicted on-time readiness, actual ready counts; report denominators and exceptions.
- Completed wait (actual unloading start − check-in), max/average and sample size; waiting-but-unstarted tracked separately.
- On-time readiness relative to scheduled opening, actual opening separately, bay/volunteer utilisation over the observation window, setup duration and number of schedule revisions/unresolved assignments.
- Assistance request count, resolution rate/time; P1 simulated winning/confirmed premium amount.
- Benchmark FCFS and optimised policies against the same synthetic data and arriving disruptions. Numeric improvements must come from actual tests.

## 6. Vendor user flow and features

1. **Access**: receive private link → exchange token for event-scoped session → view event → accept/decline. Expired/revoked/redeemed links rejected; organiser may reissue.
2. **Onboarding**: validate business details, stall size/utilities/category, vehicle, ETA, unload/setup durations, helper requirements. Edit within stage rules.
3. **Stall selection**: browse published layout, see dimensions/facilities and availability; choose standard allocation or eligible premium stall (P1); see own bid status/next minimum; place/increase bid; if outbid, bid elsewhere; confirm winning reservation; view final stall and simulated fee.
4. **Before arrival**: view own published recommendation, bay, unloading time, helper count, stall, projected readiness; receive updates and acknowledge; update ETA/report early/late arrival.
5. **On arrival**: check in; see waiting status, including if no assignment; wait until organiser calls them to bay. Acknowledging instructions does not confirm arrival or bay occupancy.
6. **Setup**: follow assigned instructions; report setup issues to the organiser (who can record a disruption if needed). Dedicated volunteer assistance requests are available after OPEN. Organiser confirms actual unload start/finish; vendor declares readiness after finish. Owner can correct with reason.
7. **During event**: see zone/primary volunteer and consented contact if available; submit assistance or extra-helper request; see progress; cancel unstarted request or ask owner to cancel active work; report issue resolved. No access to other vendors' private details.

## 7. Volunteer user flow

- Redeem a separate scoped invitation; see own zone, shift, assigned tasks and necessary contact/location details.
- Report availability; organiser handles changes during active work.
- See current, upcoming and past tasks of their own.
- During setup, receive reserved unloading work; owner records actual execution.
- During event, accept assigned request, start work, add notes, resolve or report inability to complete. Owner may reassign/requeue.
- One active work task per volunteer; role and event scope enforced server-side.

## 8. Auction rules and edge cases

- Integer INR paise; winning bid is additional to base fee. No actual collection.
- Server accepts bid only if vendor confirmed/eligible, stall available/premium, auction open and before authoritative deadline, amount >= reserve for first bid or highest + increment for subsequent bid.
- At most one active leading bid per vendor. Leader may increase own lead. Outbid vendor may bid on another stall; losing bids never automatically reactivate. No concealed switching while leading.
- Validate/insert/update leader atomically, reject equal or too-low/late/duplicate bid correctly. Idempotency keys avoid repeat effects.
- At close highest eligible leading bidder reserved pending confirmation. If vendor declines or confirmation deadline expires, release to standard pool; never automatically charge/award historical losing bids.
- Vendors without confirmed premium allocation remain eligible for standard matching. Unmatched cases require owner resolution, not forced paid upgrade.
- Reject amendments that invalidate active leading bids; owner can explicitly cancel round and revert to standard rather than silently modifying rules.
- Audit every bid and allocation decision; loser identity/contact is not exposed to other vendors.

## 9. State machines and exception behaviour

Vendor progression: INVITED → CONFIRMED → ALLOCATED → SCHEDULED → WAITING → CALLED → UNLOADING → SETTING_UP → READY.
- A SCHEDULED vendor left unassigned by a newly published plan returns to ALLOCATED; a WAITING vendor stays WAITING. A DECLINED vendor may accept again during ONBOARDING. An unanswered invitation cannot be accepted after allocation is finalised.
- Cancellation or NO_SHOW releases the vendor's stall. CANCELLED is final. The organiser may reinstate a NO_SHOW vendor with a reason: they keep their stall if it is still free, otherwise the organiser picks another compatible free stall. Reinstatement returns them to ALLOCATED and triggers a replan. No other stall changes after finalisation.
- Invite can be DECLINED. Confirmed/allocated/scheduled/waiting vendor can be CANCELLED; allocated/scheduled can be marked NO_SHOW by organiser. No automatic physical release on cancellation mid-operation.
- ALLOCATED may check in to WAITING without a schedule; a proposal may assign that waiting vendor without changing their operational state. CALLED → WAITING is allowed only on organiser retraction.
- Vendor readiness flag is separate from projected risk; unscheduled/stale/acknowledged are independent status fields, not lifecycle states.
- Event opening does not imply all stalls ready. Remaining exceptions are visible.

Assistance: OPEN → ASSIGNED → IN_PROGRESS → RESOLVED; OPEN/ASSIGNED may become CANCELLED. Owner may requeue/reassign after releasing resources; in-progress cancellation requires confirmation. Vendor can report resolution but volunteer or owner records formal closure.

Disruption actions:
| Trigger | Required response |
|---|---|
| Early or simultaneous arrivals | Check in, compare feasible queue alternatives; no double occupancy |
| Late ETA/no-show | Preserve completed data; free future slot, recompute |
| Bay unavailable | Lock actual occupants; reassign only future work |
| Helpers unavailable | Respect remaining shifts and busy tasks; leave unresolved if necessary |
| Unload overrun | Extend actual interval; delay/replan future tasks |
| Opening/cutoff change | Recompute readiness with operational constraints |
| Solver timeout or infeasible | Publish only verified feasible candidate; report unresolved and preserve last safe instructions |

Bay closures and volunteer absences are time-bounded (open-ended if no end is given). Volunteer availability changes go through the volunteer availability action; deadline changes after finalisation go through a disruption. So do corrections to a vendor's durations, helper count, vehicle or utilities; a utility correction the allocated stall cannot meet is rejected.

## 10. Optimisation requirements

The solver specification is in ARCHITECTURE.md. Hard constraints: one active vendor/bay, compatible bays and vehicles, known ETA, load-in window, individual helper shifts and exclusive occupancy, protected work, readiness = unload end + estimated setup. Optimise in priority order: on-time stalls; total scheduled vendors; waiting; during replanning schedule stability; makespan. Bidding revenue must not influence logistics priority.

## 11. Locked priorities

| Priority | Scope |
|---|---|
| P0 | Auth and tenancy; configurable venue; vendors/volunteers; standard allocation; initial scheduling; live states, check-in and ETA; dynamic proposals and publication; in-app notifications; assistance; analytics and reproducible benchmark; working AWS deployment |
| P1 | Premium bidding (locked product feature, after P0 path works); CSV import, QR check-in, templates/advanced rotation and optional real-time transport |
| Deferred | Actual payments, native apps, visitor ticketing/marketplace, GPS/IoT, automated telephony or messaging, advanced enterprise features, post-event dismantling |

If a P1 feature cannot be completed, mark it as unavailable. Do not claim it exists. Priorities reflect the proposed implementation order, not a change in the locked product vision.

## 12. Acceptance

- Synthetic event works from creation through allocation, setup, disruption recovery, opening, assistance and archive.
- No conflicting stall, bay, volunteer or auction assignments; authorisation and stage validation hold under concurrent updates.
- Proposals, publication, notifications and acknowledgements are versioned; unresolved work is explicit.
- Actual metrics and simulated benchmark labelled and reproducible.
- Deployment works on AWS using non-sensitive synthetic data.
