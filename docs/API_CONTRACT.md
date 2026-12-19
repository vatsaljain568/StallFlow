# StallFlow — REST API Contract

Version 1.2 | Backend integration contract | Team Cold Start

This file defines the initial agreed API boundary for independently developed clients. Implement it as written or explicitly agree on a revision before both consumers diverge. FastAPI-generated OpenAPI at /openapi.json must match the implemented contract. Do not create frontend design documentation.

## 1. Conventions

- Base path /api/v1; JSON UTF-8; UUIDs as strings. All timestamps ISO 8601 with offsets; return UTC. Currency in INR paise (integer). Durations integer minutes, geometry metres. Validate all input.
- Roles in route tables: O = organiser, V = vendor, H = volunteer/helper, M = any authenticated member of requested event. Role and event scope derived from validated identity, never from request body. V and H only get their own permitted data unless explicitly indicated.
- Organiser sends Authorization: Bearer <Cognito access token>. Vendor/volunteer sends server-issued session cookie. Mutating cookie requests also send X-CSRF-Token obtained from session endpoint; enforce allowed origin. Invitation exchange requires approved origin and one-time token.
- Use 200 for successful get/update/action, 201 for new resource, 202 for queued compute job, 204 for logout/delete where applicable.
- Collections return {"items":[...],"next_cursor":null}; optional limit/cursor for long lists. Responses below show domain fields; when an endpoint returns an entity add id, event_id (where applicable), created_at/updated_at.
- Errors: 400 malformed; 401 unauthenticated/expired; 403 forbidden; 404 unknown or inaccessible; 409 conflict/invalid stage/stale version/occupied resource; 422 validation; 429 rate limit; 503 transient dependency.
- Error envelope: {"error":{"code":"STALE_REVISION","message":"The event changed; recompute your proposal.","details":{"current_revision":12},"request_id":"..."}}. Adapt FastAPI validation errors to this envelope.
- Mutations with financial/scheduling/occupancy effect require Idempotency-Key header (bids, finalisation, publish, check-in, call/start/finish, corrections, assistance assign/resolve). Same key and payload gives prior result; same key with different payload returns 409. For an event mutation, return current planning_revision where pertinent.

## 2. Identity and sessions

| Method & route | Role | Input / output |
|---|---|---|
| GET /me | M | actor_type, actor_id, event_id for participant, name (null until set for a new organiser) |
| PATCH /me | O | {display_name}; Cognito access tokens carry no name, so the organiser sets it here |
| POST /auth/invitations/exchange | Public | {token}; returns actor_type, actor_id, event_id, expires_at, csrf_token; sets session cookie |
| GET /auth/session | V,H | Valid participant identity, expires_at, csrf_token |
| POST /auth/logout | V,H | Revoke session, clear cookie |
| POST /events/{event_id}/invitations | O | {subject_type:VENDOR/VOLUNTEER, subject_id, expires_at?}; ONBOARDING until CLOSED; returns id, expires_at, raw invitation token once |
| GET /events/{event_id}/invitations | O | Invitation metadata/status, never raw tokens |
| POST /events/{event_id}/invitations/{id}/revoke | O | {revoke_sessions:true} |

Invitation exchange failures return 401 with INVITATION_INVALID, INVITATION_EXPIRED, INVITATION_USED or INVITATION_REVOKED; an expired or revoked participant session returns 401 SESSION_EXPIRED.

Local development only: there is no login endpoint. `uv run python -m app.cli.dev_token --user <name>` (from backend) prints a short-lived organiser bearer token for a synthetic identity. It runs only with DEV_AUTH_ENABLED, keeps its key pair in a git-ignored folder, and production refuses it. Vendors and volunteers use the real invitation flow locally; add the local client origin to CLIENT_ORIGINS.

Share private invitation links with opaque token in a URL fragment or pass token manually. Exchange via POST, remove token from client URL, never put tokens in API query strings/logs. Organiser OIDC login uses Cognito directly; not a custom password endpoint. /me requires valid role identity (organiser not tied to a single event).

## 3. Events

| Method & route | Role | Input / output |
|---|---|---|
| POST /events | O | EventCreate (optional is_synthetic, default false, immutable) → event, stage DRAFT, planning_revision |
| GET /events | O | Owned events only |
| GET /events/{event_id} | M | Role-scoped event details; omit other participants/private data |
| PATCH /events/{event_id} | O | Editable event fields and expected_revision for plan-affecting changes; setup_start_at, load_in_end_at and opening_at are rejected after finalisation (use DEADLINE_CHANGED) |
| POST /events/{event_id}/transition | O | {target_stage: ONBOARDING, SETUP_ACTIVE, OPEN or CLOSED, expected_revision, reason?}; prerequisites in PRD section 4. ALLOCATION_FINALIZED is reached only through allocations/finalize. Unmet prerequisites return 409 INVALID_TRANSITION with details.blockers |
| GET /events/{event_id}/operations | O | Operations snapshot, section 12 |

EventCreate:
```json
{
  "name": "Winter Fest (synthetic)",
  "location": "Demo venue",
  "timezone": "Asia/Kolkata",
  "setup_start_at": "2026-12-24T06:30:00+05:30",
  "load_in_end_at": "2026-12-24T09:45:00+05:30",
  "opening_at": "2026-12-24T10:00:00+05:30",
  "end_at": "2026-12-24T19:00:00+05:30",
  "base_fee_paise": 500000,
  "arrival_buffer_min": 5
}
```
Sample dates are illustrative; demo seeds generate times relative to the current time. Validate IANA timezone and time ordering. Stage enum DRAFT, ONBOARDING, ALLOCATION_FINALIZED, SETUP_ACTIVE, OPEN, CLOSED. Set actual_opened_at on OPEN transition using server timestamp. Use a configurable simulated clock only in an isolated benchmark/test scenario, never real production deadline checks.

## 4. Venue geometry

| Method & route | Role | Input / output |
|---|---|---|
| GET /events/{event_id}/venue/draft | O | Latest editable layout, layout_version, draft_revision, planning_revision, issues |
| PUT /events/{event_id}/venue/draft | O | LayoutDocument + expected_draft_revision; saves even with geometric issues and returns {draft_revision, valid, issues}; malformed documents are 422 |
| POST /events/{event_id}/venue/validate | O | LayoutDocument; returns valid flag and issues with element IDs and field paths |
| POST /events/{event_id}/venue/publish | O | {expected_draft_revision,expected_revision}; DRAFT/ONBOARDING only; 422 with issues if invalid; publish version and derive resources transactionally |
| PATCH /events/{event_id}/loading-bays/{bay_id} | O | {availability_start_at?, availability_end_at? (null = event window), expected_revision}; runtime bay hours, geometry unchanged |
| GET /events/{event_id}/venue | M | Published venue, section 12; vendors also get per-stall availability and compatibility |

LayoutDocument (element ID is a UUID generated by the client on create, or by the server if omitted; unique within the layout and kept when moving/resizing). zone_id must reference a zone of the event:
```json
{
  "width_m": 36,
  "height_m": 24,
  "elements": [
    {
      "id": "00000000-0000-4000-8000-000000000001",
      "kind": "STALL",
      "code": "S01",
      "x_m": 2, "y_m": 2, "width_m": 3, "height_m": 3,
      "rotation_deg": 0, "zone_id": null,
      "properties": {
        "stall_class": "STANDARD",
        "electricity": true, "water": false,
        "allowed_categories": ["FOOD"],
        "min_bid_paise": null
      }
    },
    {
      "id": "00000000-0000-4000-8000-000000000002",
      "kind": "LOADING_BAY",
      "code": "B01",
      "x_m": 20, "y_m": 15, "width_m": 5, "height_m": 3,
      "rotation_deg": 0, "zone_id": null,
      "properties": {
        "allowed_vehicle_types": ["CAR","VAN"],
        "active": true,
        "availability_start_at": null,
        "availability_end_at": null
      }
    }
  ]
}
```
Element kinds: STALL, LOADING_BAY, ENTRANCE, EXIT, WAITING_AREA, FOOD_COURT, VOLUNTEER_HQ, WALKWAY, OBSTACLE. Position origin top-left, x right/y down, width/height positive. Coordinates use 0.01 metre precision; optional grid_increment_m in layout metadata supports snapping but is not a constraint on valid layout edits. Rotation turns clockwise about the element centre. Any angle from 0 up to (not including) 360, with at most 2 decimals, is accepted; whole quarter turns use exact edge comparison, other angles use the real rotated rectangle. Validate actual rotated bounds and intersections. Separate zone association from physical overlapping elements. STALL, LOADING_BAY, ENTRANCE, EXIT, WAITING_AREA, FOOD_COURT, VOLUNTEER_HQ and OBSTACLE may not overlap one another; touching edges is allowed. WALKWAY may overlap only WALKWAY, ENTRANCE, EXIT and WAITING_AREA. A stall's derived width_m/length_m are the element's width_m/height_m. Empty allowed_categories = no category restriction. Standard/premium/reserved; only premium accepts min_bid_paise. Return issue codes OUT_OF_BOUNDS, OVERLAP, DUPLICATE_CODE, INVALID_DIMENSIONS, MISSING_REQUIREMENT. A bay's active flag (default true) is set in the layout; temporary closures use BAY_CLOSED. Validate at least one stall and one active loading bay before publish. Freeze after allocation finalised; operational closures have separate API.

## 5. Vendors and volunteers

| Method & route | Role | Input / output |
|---|---|---|
| POST /events/{event_id}/vendors | O | VendorCreate; DRAFT/ONBOARDING only |
| GET /events/{event_id}/vendors | O | Filters state/category; vendor summaries |
| GET /events/{event_id}/vendors/{vendor_id} | O,V own | Full permitted vendor detail |
| PATCH /events/{event_id}/vendors/{vendor_id} | O,V own | name, category and requirement fields until allocation is finalised; contact_name, contact_phone and notes until CLOSED; a material plan change bumps revision |
| POST /events/{event_id}/vendors/{vendor_id}/respond | V own,O | {accepted:boolean}; accepting is allowed only in DRAFT/ONBOARDING (409 INVALID_TRANSITION later); a DECLINED vendor may accept again then; declining stays allowed |
| POST /events/{event_id}/vendors/{vendor_id}/cancel | O,V own | {reason}; CONFIRMED, ALLOCATED, SCHEDULED or WAITING only (a CALLED vendor is retracted first; an INVITED vendor declines); releases the stall; final |
| POST /events/{event_id}/vendors/{vendor_id}/no-show | O | {reason}; ALLOCATED/SCHEDULED only; releases the stall |
| POST /events/{event_id}/vendors/{vendor_id}/reinstate | O | {reason,stall_id?,expected_revision}; NO_SHOW only, returns to ALLOCATED; reuses the old stall if free, else stall_id is required and must be compatible and free (409 STALL_UNAVAILABLE) |
| POST /events/{event_id}/vendors/import | O, P1 | Multipart: `file` (UTF-8 CSV, up to 256 KiB and 500 rows) and `commit` (false = preview, true = create). A commit needs an Idempotency-Key and is all or nothing |
| GET /events/{event_id}/vendors/import/template | O, P1 | CSV with the column names and one example row |
| POST /events/{event_id}/zones | O | {name,primary_volunteer_id?,general_volunteer_ids?: [id]} |
| GET /events/{event_id}/zones | M | Role-filtered zones and consented contact |
| PATCH /events/{event_id}/zones/{zone_id} | O | Name, primary volunteer and general volunteers |
| POST /events/{event_id}/volunteers | O | VolunteerCreate |
| GET /events/{event_id}/volunteers | O | All event volunteers and availability |
| GET /events/{event_id}/volunteers/{volunteer_id} | O,H own | Own/owner details |
| PATCH /events/{event_id}/volunteers/{volunteer_id} | O | Name, contact_phone, contact consent, shift, zone, active flag |
| POST /events/{event_id}/volunteers/{volunteer_id}/availability | O,H own | {available:boolean,until_at?,reason?}; the only route for availability changes; records a disruption; active task preserved until confirmed release |
| GET /events/{event_id}/volunteers/{volunteer_id}/tasks | O,H own | ?state=CURRENT, UPCOMING, PAST or ALL (default: current and upcoming); section 12 |

VendorCreate:
```json
{
  "name": "Demo Handmade Candles",
  "contact_name": "Demo Vendor",
  "contact_phone": null,
  "category": "CRAFT",
  "required_width_m": 3,
  "required_length_m": 3,
  "requires_electricity": false,
  "requires_water": false,
  "vehicle_type": "VAN",
  "eta_at": "2026-12-24T07:00:00+05:30",
  "unload_min": 15,
  "setup_min": 25,
  "helpers_required": 1,
  "notes": ""
}
```
Vehicle enum CAR, VAN, SMALL_TRUCK, LARGE_TRUCK, HAND_CARRY (needs a bay that allows it). Only name and category are required on create; required dimensions, utilities, vehicle_type, eta_at, unload_min, setup_min and helpers_required (0 or more) may be null until completed by the organiser or vendor. Vendors with incomplete requirements are unmatched with REQUIREMENTS_INCOMPLETE. Event may constrain categories through layout properties. Vendor state initially INVITED; accepted changes to CONFIRMED. Vendor cannot edit owner, state, assigned bay, stall or resources via PATCH. Reject requirement edits after allocation freeze except authorised correction; corrections invalidating auction lead require explicit cancellation.
VolunteerCreate: {"name":"Demo Helper","zone_id":null,"shift_start_at":"...","shift_end_at":"...","active":true,"contact_phone":null,"share_contact":false}. Contact is visible to vendor only for assigned zone/helper with consent.

## 6. Allocation and premium auction

| Method & route | Role | Input / output |
|---|---|---|
| POST /events/{event_id}/vendors/{vendor_id}/allocation-preference | O,V own | {preference:"STANDARD" or "PREMIUM"}; reject switch while leading |
| PUT /events/{event_id}/auction | O, P1 | {open_at,close_at,confirmation_deadline,min_increment_paise}; DRAFT config |
| POST /events/{event_id}/auction/open | O, P1 | {expected_revision}; validate venue, deadlines, capacity |
| GET /events/{event_id}/auction | O,V, P1 | Auction status/deadline, premium stall summaries; vendor own bids only, anonymised leaders |
| POST /events/{event_id}/auction/bids | V, P1 | {stall_id,amount_paise}; Idempotency-Key required; returns accepted bid and leader status |
| POST /events/{event_id}/auction/close | O, P1 | Close at/after deadline; atomically reserve winners; idempotent |
| POST /events/{event_id}/auction/cancel | O, P1 | {reason}; before allocation finalisation; release unconfirmed premium reservations safely |
| POST /events/{event_id}/allocations/{allocation_id}/confirm | O,V own, P1 | {accepted:boolean}; confirm reservation or release before deadline |
| POST /events/{event_id}/allocations/preview | O | {seed?,expected_revision,pins?:[{vendor_id,stall_id,source:"STANDARD" or "RESERVED"}]}; returns candidate, unmatched, reasons, seed, base_revision. Incompatible or taken pins are rejected (INCOMPATIBLE_STALL, STALL_UNAVAILABLE); reserved stalls are assigned only by pin |
| POST /events/{event_id}/allocations/finalize | O | {candidate_id,expected_revision,excluded_vendors:[{vendor_id,reason}]} |
| GET /events/{event_id}/allocations | O | Active and historical allocation records |
| GET /events/{event_id}/vendors/{vendor_id}/allocation | O,V own | Own stall, source, confirmation and base/premium/total simulated amount |

Bid summary shape: {"stall_id":"...","highest_bid_paise":300000,"minimum_next_bid_paise":350000,"my_status":"LEADING","closes_at":"..."}. Errors AUCTION_CLOSED, BID_TOO_LOW, INCOMPATIBLE_STALL, ALREADY_LEADING, STALL_UNAVAILABLE. Finalize validates frozen layout, matching, no unresolved premium reservations, current revision and uniqueness; transitions event to ALLOCATION_FINALIZED. Record candidate snapshot and seed server-side; preview does not commit stalls. If P1 disabled, return explicit FEATURE_DISABLED and support normal standard allocation.

## 7. Scheduling and rescheduling

| Method & route | Role | Input / output |
|---|---|---|
| POST /events/{event_id}/schedules/generate | O | {expected_revision,kind:"INITIAL" or "REPLAN"}; 202 job metadata |
| GET /events/{event_id}/schedule-jobs/{job_id} | O | Status QUEUED/RUNNING/DONE/FAILED/STALE, proposal_id?, error_code? |
| GET /events/{event_id}/schedule-jobs | O | All jobs, newest first, including automatic replans; optional status filter |
| GET /events/{event_id}/schedules | O | Versions, statuses, metrics |
| GET /events/{event_id}/schedules/{schedule_id} | O | Candidate assignments, base revision, diff, solver result, unresolved; publish_blockers: reason codes that would refuse publishing a current proposal (empty otherwise) |
| GET /events/{event_id}/schedules/published | O | Current published plan, section 12 |
| POST /events/{event_id}/schedules/manual-proposal | O | {expected_revision,base_schedule_id,changes:[{vendor_id,bay_id,unload_start_at,volunteer_ids:[]}]}; validated candidate |
| POST /events/{event_id}/schedules/{schedule_id}/publish | O | {expected_revision}; revision must equal the proposal's base_revision; atomic publish after revalidation against live state, idempotent |
| GET /events/{event_id}/vendors/{vendor_id}/schedule | O,V own | Own published assignment and validity, section 12 |
| POST /events/{event_id}/vendors/{vendor_id}/schedule/ack | O,V own | {schedule_id}; reject stale/non-owned assignment |

Schedule proposal example (all values synthetic and partial):
```json
{
  "id": "00000000-0000-4000-8000-000000000099",
  "event_id": "00000000-0000-4000-8000-000000000010",
  "number": 2,
  "base_revision": 12,
  "status": "PROPOSED",
  "solver_status": "FEASIBLE",
  "assignments": [
    {
      "vendor_id":"00000000-0000-4000-8000-000000000011",
      "bay_id":"00000000-0000-4000-8000-000000000002",
      "volunteer_ids":[],
      "recommended_arrival_at":"2026-12-24T01:40:00Z",
      "unload_start_at":"2026-12-24T01:45:00Z",
      "unload_end_at":"2026-12-24T02:00:00Z",
      "estimated_ready_at":"2026-12-24T02:25:00Z",
      "classification":"ON_TIME",
      "reason_codes":[]
    }
  ],
  "metrics":{"scheduled_count":1,"on_time_count":1,"unassigned_count":0},
  "diff":[{"vendor_id":"00000000-0000-4000-8000-000000000011","reason":"BAY_CLOSED","changed_fields":["bay_id","unload_start_at"]}]
}
```
Example assignment above requires zero helpers. Unassigned assignment contains nullable bay and times, classification UNSCHEDULED and reason; late ready classification LATE. Locked/completed operations include actual state separately. Solver status OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN, MODEL_INVALID, or validated FALLBACK. Proposal failed/infeasible/unknown without a feasible solution is not publishable. Published plan includes current revision and, per assignment, validity (VALID or STALE), stale_reason and acknowledged_at.

## 8. Live operations and disruptions

| Method & route | Role | Input / output |
|---|---|---|
| POST /events/{event_id}/vendors/{vendor_id}/eta | O,V own | {eta_at,reason?}; revision/job only if the change is material |
| POST /events/{event_id}/vendors/{vendor_id}/check-in | O,V own | {notes?}; ALLOCATION_FINALIZED or SETUP_ACTIVE; actual check-in set by server; WAITING |
| POST /events/{event_id}/vendors/{vendor_id}/call | O | {schedule_id}; SETUP_ACTIVE only; reserves the planned bay/helpers; returns {operation_id,bay_id,volunteer_ids,called_at,expected_end_at} |
| POST /events/{event_id}/vendors/{vendor_id}/retract-call | O | {reason}; release reservation, WAITING |
| POST /events/{event_id}/vendors/{vendor_id}/unloading/start | O | {operation_id}; record actual start, use current validated authorisation |
| POST /events/{event_id}/vendors/{vendor_id}/unloading/finish | O | {operation_id}; record actual end, release resources, SETTING_UP |
| POST /events/{event_id}/vendors/{vendor_id}/ready | O,V own | {notes?}; READY only after finish |
| POST /events/{event_id}/vendors/{vendor_id}/corrections | O | {checked_in_at?,unload_start_at?,unload_end_at?,ready_at?,reason}; corrects already-recorded times only, in chronological order, not in the future, without overlapping another operation on the bay; old values audited; no state change; not after CLOSED |
| POST /events/{event_id}/disruptions | O | Typed disrupter with target and details; bump revision and enqueue replan if material |
| GET /events/{event_id}/disruptions | O | Audit records, recent first |

Typed disruption body: {"type":"BAY_CLOSED","target_id":"...","details":{"reason":"Equipment problem","until_at":null},"expected_revision":12}.
Supported explicit types: BAY_CLOSED (details until_at, null = open-ended), BAY_REOPENED, UNLOAD_OVERRUN (details expected_end_at), DEADLINE_CHANGED (details setup_start_at/opening_at/load_in_end_at), REQUIREMENT_CORRECTION (any of unload_min, setup_min, helpers_required, vehicle_type, requires_electricity, requires_water; after finalisation only). A utility change the allocated stall cannot meet returns 409 INCOMPATIBLE_STALL. unload_min, helpers_required and vehicle_type cannot change once unloading starts (retract a CALLED vendor first); setup_min can change until READY. ETA, check-in, cancellations, volunteer availability and readiness enter audit through dedicated routes. Validate target/action once; do not duplicate effects by separately posting the same trigger. Worker enqueues only plan-relevant changes. Return {"planning_revision":13,"job_id":"...","affected_vendor_ids":[...]}. job_id null if no replan is needed/eligible. If a closed bay has an unload in progress, the response also lists requires_onsite_intervention:[operation_id]; the system never assumes the vehicle moved. planning_revision rises only on material changes (ARCHITECTURE.md section 8).

Call validates current published assignment, arrived state, bay/helper free and active, window, assignment validity and compatibility; it does not take expected_revision. Early calls are allowed if they do not push another valid assignment past the slip threshold (409 RESOURCE_RESERVED). Substituting bay or helpers needs a published manual proposal. Stale assignments return 409 STALE_ASSIGNMENT. 409 RESOURCE_OCCUPIED, RESOURCE_RESERVED, STALE_ASSIGNMENT, STALE_REVISION, INVALID_TRANSITION, CUT_OFF_PASSED on conflict. Cancelled/no-show cannot release in-progress vehicle magically. No vendor self-authorisation.

### Setup issue reports

| Endpoint | Role | Contract |
|---|---|---|
| POST /events/{event_id}/vendors/{vendor_id}/report-issue | O,V own | {description}; allowed during SETUP_ACTIVE; creates owner-visible report, not a schedule mutation |
| GET /events/{event_id}/vendor-reports | O | List setup issues and assistance feedback for the event |

Owner records a separate disruption when a report affects planning. Issue reports do not automatically assign or release volunteers.

## 9. Vendor assistance during event

| Method & route | Role | Input / output |
|---|---|---|
| GET /events/{event_id}/vendors/{vendor_id}/assigned-volunteer | O,V own | Zone, primary if set, general (list), availability, consented contact |
| POST /events/{event_id}/assistance | V own,O | {vendor_id for O,category,description,priority,helpers_requested}; owner scope derived for V |
| GET /events/{event_id}/assistance | O,V,H | Owner all, vendor own, helper assigned only; filter status |
| GET /events/{event_id}/assistance/{id} | O,V own,H assigned | Request and allowed assignments |
| PATCH /events/{event_id}/assistance/{id} | O | {priority?,helpers_requested?,reason}; priority until RESOLVED/CANCELLED; helper count only while OPEN or ASSIGNED (changing it on ASSIGNED releases helpers and returns to OPEN) |
| POST /events/{event_id}/assistance/{id}/notes | O,H assigned | {note}; append-only, visible to organiser and assigned volunteers |
| GET /events/{event_id}/assistance/{id}/eligible-volunteers | O | Active, available, on-shift, idle volunteers with zone_role PRIMARY, GENERAL or OTHER |
| POST /events/{event_id}/assistance/{id}/assign | O | {volunteer_ids:[...],reason?}; enforce availability and full requested count |
| POST /events/{event_id}/assistance/{id}/auto-assign | O | Choose eligible idle zone helpers (primary, then general); queue if insufficient |
| POST /events/{event_id}/assistance/{id}/start | O,H assigned | {notes?}; active task state |
| POST /events/{event_id}/assistance/{id}/feedback | V own | {description}; report resolution feedback, no formal state change |
| POST /events/{event_id}/assistance/{id}/resolve | O,H assigned | {resolution_note}; release all work reservations transactionally |
| POST /events/{event_id}/assistance/{id}/unable | assigned volunteer | {reason}; adds a note and alerts the organiser; helpers stay assigned until requeued |
| POST /events/{event_id}/assistance/{id}/requeue | O | {reason,confirmed_released:true} if work active |
| POST /events/{event_id}/assistance/{id}/cancel | O,V own before start | {reason,confirmed_released?} |

Categories ELECTRICITY, WATER, EQUIPMENT, SUPPLIES, EXTRA_HELP, GENERAL. Priority LOW, NORMAL, HIGH (HIGH is operational escalation, not medical/emergency dispatch). Helpers requested positive integer; only organiser can override request after submission with recorded reason. Request states OPEN, ASSIGNED, IN_PROGRESS, RESOLVED, CANCELLED. No overlapping active reservations. An assigned volunteer can report inability with the unable action (or an availability update); organiser requeues/assigns. If no available capacity, return OPEN with queue reason and alert rather than falsely marking assigned. Requests are assigned only by assign or auto-assign; there is no automatic or background assignment, and the organiser is notified when a volunteer frees up while requests are queued. Vendor can send resolution feedback via the feedback endpoint; formal resolution stays organiser/helper.

## 10. Updates, analytics, benchmark and health

| Method & route | Role | Input / output |
|---|---|---|
| GET /events/{event_id}/notifications | M | Own recipient notifications (ORGANISER, VENDOR or VOLUNTEER); owner can see event operations summary separately |
| POST /events/{event_id}/notifications/{id}/read | M own | Set read time, idempotent |
| GET /events/{event_id}/analytics | O | Actuals and projections separately, counts, denominators, observation interval and sample size |
| POST /events/{event_id}/benchmark | O (is_synthetic events only, else 403 NOT_SYNTHETIC) | {seed,scenario:"DEFAULT"}; run reproducible FCFS vs solver simulation, 202 if queued |
| GET /events/{event_id}/benchmark/{run_id} | O | Status, scenario/seed and identical-condition comparison metrics |
| GET /events/{event_id}/benchmark | O | Past runs, newest first: run_id, seed, scenario, status, created_at, completed_at |
| GET /health/live | Public | Process alive, no environment details |
| GET /health/ready | Public | DB readiness (200/503), no secrets |

Persist benchmark runs in benchmark_runs as described in ARCHITECTURE.md. Synthetic test/benchmark APIs must not mutate real event state. Notification kinds SCHEDULE_UPDATED, PLAN_STALE, CALLED, AUCTION_OUTBID, AUCTION_RESULT, ASSISTANCE_UPDATED, SETUP_ISSUE_REPORTED. Include event, recipient, safe message/payload, creation time and read time. Plan acknowledgement is recorded on the schedule assignment through the schedule/ack route. Notifications are per event; there is no combined inbox.

## 11. Integration milestones

Use generated OpenAPI as machine-readable schema after scaffold. Test request and response examples via API integration tests. Return stable fields even for optional unavailable data (null/empty array plus explicit status). Do not rely on external client's validation. Version breaking changes with team agreement; update contract and tests together.

## 12. Response shapes

All values are synthetic. Unknown values are null and empty collections are []. Metrics with no samples are null, never zero.

### Operations snapshot — GET /events/{event_id}/operations

```json
{
  "event_id": "uuid", "stage": "SETUP_ACTIVE", "planning_revision": 12, "server_time": "2026-12-24T01:40:00Z",
  "counts": {"vendors_by_status": {"WAITING": 2, "UNLOADING": 1}, "ready_count": 0},
  "forecast": {"on_time_count": 8, "late_count": 1, "unscheduled_count": 0},
  "vendors": [{"vendor_id": "uuid", "name": "Demo Candles", "status": "CALLED", "stall_id": "uuid",
    "checked_in_at": "2026-12-24T01:35:00Z", "ready_at": null, "assignment": null}],
  "bays": [{"bay_id": "uuid", "code": "B01", "active": true, "closed": false, "closed_until_at": null,
    "availability_start_at": "2026-12-24T01:00:00Z", "availability_end_at": "2026-12-24T04:15:00Z", "operation_id": "uuid"}],
  "volunteers": [{"volunteer_id": "uuid", "name": "Demo Helper", "on_shift": true, "available": true, "busy": false}],
  "active_operations": [{"operation_id": "uuid", "vendor_id": "uuid", "bay_id": "uuid", "volunteer_ids": [],
    "state": "CALLED", "called_at": "2026-12-24T01:38:00Z", "actual_start_at": null, "expected_end_at": "2026-12-24T02:00:00Z"}],
  "published_schedule": {"id": "uuid", "number": 2},
  "latest_job": {"id": "uuid", "status": "DONE", "trigger": "BAY_CLOSED", "target_revision": 12, "proposal_id": "uuid", "error_code": null},
  "setup_issue_report_count": 0
}
```

A vendor's assignment object, when present, has the fields of a published assignment below.

### Published venue — GET /events/{event_id}/venue

```json
{
  "layout_version": 1, "width_m": 36, "height_m": 24,
  "elements": [
    {"id": "uuid", "kind": "STALL", "code": "S01", "x_m": 2, "y_m": 2, "width_m": 3, "height_m": 3, "rotation_deg": 0,
      "zone_id": null, "properties": {"stall_class": "STANDARD", "electricity": true, "water": false,
        "allowed_categories": [], "min_bid_paise": null},
      "vendor_view": {"availability": "AVAILABLE", "compatible": false, "incompatibility_reasons": ["MISSING_WATER"]}},
    {"id": "uuid", "kind": "LOADING_BAY", "code": "B01", "x_m": 20, "y_m": 15, "width_m": 5, "height_m": 3, "rotation_deg": 0,
      "zone_id": null, "properties": {"allowed_vehicle_types": ["VAN"], "active": true},
      "runtime": {"closed": false, "availability_start_at": "2026-12-24T01:00:00Z", "availability_end_at": "2026-12-24T04:15:00Z"}}
  ]
}
```

vendor_view appears only for vendors, on stalls. availability is AVAILABLE or UNAVAILABLE (allocated, reserved for another vendor, or RESERVED class) and never names another vendor. compatible is null while the vendor's requirements are incomplete. Reasons: TOO_SMALL, MISSING_ELECTRICITY, MISSING_WATER, CATEGORY_NOT_ALLOWED. AVAILABLE does not promise that stall.

### Published schedule

GET /events/{event_id}/schedules/published returns {"schedule": null} before first publication, otherwise:

```json
{
  "schedule": {"id": "uuid", "number": 2, "base_revision": 11, "current_revision": 12, "status": "PUBLISHED",
    "solver_status": "FEASIBLE", "published_at": "2026-12-24T01:00:00Z",
    "assignments": [{"vendor_id": "uuid", "bay_id": "uuid", "volunteer_ids": ["uuid"],
      "recommended_arrival_at": "2026-12-24T01:40:00Z", "unload_start_at": "2026-12-24T01:45:00Z",
      "unload_end_at": "2026-12-24T02:00:00Z", "estimated_ready_at": "2026-12-24T02:25:00Z",
      "classification": "ON_TIME", "reason_codes": [], "validity": "VALID", "stale_reason": null, "acknowledged_at": null}]}
}
```

GET /events/{event_id}/vendors/{vendor_id}/schedule returns {schedule_id, number, published_at, current_revision, assignment}. assignment has the fields above with bay_code and helper_count instead of volunteer_ids; schedule_id and assignment are null when nothing applies.

### Volunteer tasks — GET /events/{event_id}/volunteers/{volunteer_id}/tasks

```json
{
  "items": [{"task_id": "uuid", "type": "UNLOADING", "state": "PLANNED", "vendor_id": "uuid", "vendor_name": "Demo Candles",
    "stall_id": "uuid", "stall_code": "S01", "bay_id": "uuid", "bay_code": "B01",
    "start_at": "2026-12-24T01:45:00Z", "end_at": "2026-12-24T02:00:00Z", "operation_id": null,
    "assistance_request_id": null, "category": null, "priority": null, "description": null, "validity": "VALID"}],
  "next_cursor": null
}
```

type is UNLOADING or ASSISTANCE. UPCOMING = PLANNED (published schedule), CURRENT = RESERVED or ACTIVE, PAST = RELEASED. A volunteer may read, but not change, assistance requests from their own past tasks.

### Analytics — GET /events/{event_id}/analytics

```json
{
  "event_id": "uuid", "observed_from": "2026-12-24T01:00:00Z", "observed_to": "2026-12-24T04:30:00Z",
  "actual": {"vendors_total": 10, "ready_count": 9, "ready_before_opening_count": 8, "waiting_not_started_count": 0,
    "wait_min": {"mean": 6.5, "max": 14, "sample_size": 9}, "setup_min": {"mean": 24.0, "sample_size": 9},
    "bay_utilisation_pct": 62.0, "volunteer_utilisation_pct": 48.0},
  "projected": {"on_time_count": 8, "late_count": 1, "unscheduled_count": 0, "denominator": 9},
  "schedule": {"published_versions": 2, "replans": 1},
  "assistance": {"request_count": 3, "resolved_count": 3, "resolution_min": {"mean": 11.0, "sample_size": 3}},
  "premium": null
}
```

Bay utilisation is occupied bay minutes over active-bay minutes from setup start to the earlier of now and load-in cutoff. Volunteer utilisation is busy minutes over shift minutes inside observed_from to observed_to. premium stays null until P1.

## 13. Client integration rules

- Cancellation is final; only NO_SHOW vendors can be reinstated.
- Calls work only in SETUP_ACTIVE, so the event must be advanced after the schedule is published.
- Volunteer availability uses the availability route, bay hours the loading-bays route, and only deadlines use DEADLINE_CHANGED. Deadlines are edited with PATCH /events only before ALLOCATION_FINALIZED.
- is_synthetic can be set only at event creation.
- Invitations are available from ONBOARDING. The raw token is returned once; to share a link again, issue a new invitation.
- No organiser contact details are exposed to vendors or volunteers.
- Follow next_cursor on lists, and handle solver statuses FALLBACK, INFEASIBLE and UNKNOWN as well as OPTIMAL and FEASIBLE.

## 14. Implemented additions and clarifications

These were added while building the local backend. They extend, and do not change, the sections above.

### Events, venue and participants
- Saving a venue draft returns the saved layout with server-generated element ids. Publishing a venue needs no Idempotency-Key: `expected_draft_revision` and `expected_revision` already stop a double publish.
- Publishing is refused with 409 `AUCTION_LOCKED` while bidding is open or a premium reservation is unanswered.
- Vendor and volunteer records show `checked_in_at` and `ready_at`. Vendors and volunteers see only a zone's name and its helpers; a helper's phone number appears only if they agreed to share it.

### Live operations (section 8)
- `POST /vendors/{id}/eta` returns `{vendor, planning_revision, job_id}`. `job_id` is null when the change is not material (a slip of up to `REPLAN_SLIP_THRESHOLD_MIN` minutes is tolerated).
- Schedule jobs include a `cause` (for example `BAY_CLOSED`, `BAY_REOPENED`, `VENDOR_ETA`, `VENDOR_CHECKED_IN`, `UNLOAD_OVERRUN`, `DEADLINE_CHANGED`, `VOLUNTEER_CHANGED`). Replans caused by several changes are coalesced into one queued job.
- The operations snapshot shows `closed_until_at` for a bay under a temporary closure.
- A vendor who never arrives does not stale their slot by themselves. The organiser marks no-show or records a delay.

### Vendor assistance (section 9)
- An assistance request shows `queue_reason` (while OPEN), `assignments` (`volunteer_id`, `name`, `state`), `resolution_note` and `cancel_reason`. `notes` are visible to the organiser and assigned helpers, never to the vendor.
- A helper's task list contains tasks of type `ASSISTANCE` with `assistance_request_id`, alongside unloading tasks.
- Vendor reports carry a `kind`: `SETUP_ISSUE` or `ASSISTANCE_FEEDBACK`. Feedback never closes the request.
- Closing the event ends all participant sessions, so a later vendor call returns 401.

### Analytics and benchmark (section 10)
- `GET /analytics` also returns an `unresolved` block: `unscheduled_vendors`, `stale_assignments`, `disruption_count`, `planning_revision`, `open_assistance_requests`, `unfinished_unloading`. Every mean carries its `sample_size`, and every projected percentage carries its denominator.
- `GET /benchmark/{run_id}/export.csv` exports a finished run as CSV with the columns `metric,fcfs,cp_sat,better`.
- At most 5 benchmark runs may be queued or running per event; the next request returns 409 `TOO_MANY_RUNS`. Benchmarks on non-synthetic events return 403 `NOT_SYNTHETIC`.
- `premium` is null when the event has no auction, otherwise `{status, bid_count, potential_paise, reserved_paise, confirmed_paise}` (simulated money).
- `actual.vendors_by_status` counts every vendor of the event by lifecycle state.

### Premium auction (section 6)
- With no auction, `GET /auction` returns `{"status":"DISABLED"}` and `open`, `close` and `cancel` return 409 `NO_AUCTION`. The earlier `FEATURE_DISABLED` response is no longer used.
- One round exists per event at a time. A cancelled round stays as history and a new round can then be saved. Rules cannot change once a round is OPEN or CLOSED (409 `AUCTION_LOCKED`); cancel first.
- `PUT /auction` requires `open_at < close_at < confirmation_deadline` and `min_increment_paise > 0`.
- `POST /auction/open` returns `{status, close_at, warnings}`. `warnings` may hold `STANDARD_CAPACITY_SHORT`. Needs the ONBOARDING stage, a published venue and at least one premium stall (409 `NO_PREMIUM_STALLS`).
- `POST /auction/bids` returns `{bid_id, amount_paise, summary}`, where `summary` is the bid summary shape in section 6. The first bid must reach the stall's `min_bid_paise`; later bids must reach the leader plus the increment. A vendor who is leading may raise their own lead but not lead elsewhere (409 `ALREADY_LEADING`). Other errors: `AUCTION_CLOSED` (also before opening), `STALL_UNAVAILABLE`, `NOT_ELIGIBLE` (not confirmed or not premium-preferring), `INCOMPATIBLE_STALL`, `BID_TOO_LOW` (details: `minimum_next_bid_paise`).
- `GET /auction` for vendors lists premium stalls with only their own `my_status` (`LEADING`, `OUTBID` or null) and `my_reservation`. For organisers it adds `bid_count` and `revenue` (`potential_paise`, `reserved_paise`, `confirmed_paise`). No leader identity is ever shown.
- For organisers `GET /auction` also returns `warnings`, which may hold `STANDARD_CAPACITY_SHORT` while bidding is still ahead during ONBOARDING.
- `POST /auction/close` returns `{status, closed_at, reservations}` and gives the same answer when repeated. 409 `AUCTION_STILL_OPEN` before the closing time. The worker closes due rounds on its own.
- `POST /allocations/{id}/confirm` returns `{id, status, premium_paise}`. 409 `CONFIRMATION_EXPIRED` after the deadline (the reservation is released), 409 `ALREADY_CONFIRMED` when declining a confirmed stall, 409 `ALLOCATION_RELEASED` when it is already released.
- Allocation preview returns 409 `AUCTION_OPEN` while bidding is open. Confirmed and reserved premium wins appear in the candidate with `source: "PREMIUM"`. Finalise returns 409 `UNRESOLVED_PREMIUM_RESERVATION` while any reservation is unanswered.
- Changing a vendor's needs while they lead or hold a premium stall, if the stall would no longer fit, returns 409 `LEAD_INVALIDATED`.
- Notification kinds `AUCTION_OUTBID` (payload: stall) and `AUCTION_RESULT` (payload: `outcome` of `WON`, `LOST`, `CANCELLED` or `EXPIRED`) never name another vendor. Both carry a ready-to-show `message`; the outbid one gives the stall code and the new highest bid.
- Not built: per-vendor rate limiting of bids.

### Vendor CSV import (section 5)
- Columns: `name`, `category` (required), `contact_name`, `contact_phone`, `required_width_m`, `required_length_m`, `requires_electricity`, `requires_water`, `vehicle_type`, `eta_at` (ISO 8601 with timezone), `unload_min`, `setup_min`, `helpers_required`, `notes`. Other columns are refused. Empty cells are left unset. Booleans accept yes/no, true/false, 1/0. Row 1 is the header; data rows are numbered from 2.
- Both modes return `{committed, row_count, valid_count, rows:[{row,name,category,status}], errors:[{row,field,code,message}]}`; a commit also returns `created` (vendor ids). Error codes per row: `REQUIRED`, `INVALID_VALUE`, `DUPLICATE_NAME` (against the file and existing vendors, ignoring case), `FORMULA_NOT_ALLOWED` (name, category, contact name or notes starting with `=`, `+`, `@` or a tab), `TOO_MANY_VALUES`.
- File problems return 422 `INVALID_FILE` (empty, not UTF-8, unknown or missing columns, no rows, more than 500 rows) or 413 `FILE_TOO_LARGE`. A commit with any bad row returns 422 `IMPORT_HAS_ERRORS` with the same report in `details` and creates nothing. Imported vendors start as INVITED. Allowed in DRAFT and ONBOARDING only.

### QR check-in (section 8)
| Method & route | Role | Input / output |
|---|---|---|
| POST /events/{event_id}/vendors/{vendor_id}/check-in-code | O, V own, P1 | {}; returns `{vendor_id, code, expires_at, qr_svg}`. The code is `SFCI.` plus a random secret, valid 12 hours, shown once; asking again replaces the previous unused code. Only in ALLOCATION_FINALIZED or SETUP_ACTIVE, for a vendor who has not checked in |
| POST /events/{event_id}/check-in/scan | O, P1 | {code}; records the arrival exactly like the manual check-in and returns `{vendor, checked_in_at}`. Each code works once |

Errors: 404 `INVALID_CODE` (unknown, malformed or another event's code), 409 `CODE_USED`, `CODE_REPLACED`, `CODE_EXPIRED`, `ALREADY_CHECKED_IN`, and the usual 409 `INVALID_TRANSITION` for the wrong stage or vendor state. Only the code's hash is stored, and it is never written to the audit log. Scanning is organiser-only. Manual check-in still works.

### Venue templates and free rotation (section 4)
| Method & route | Role | Input / output |
|---|---|---|
| POST /venue-templates | O, P1 | {name, source_event_id}; saves the event's draft (or, with no draft, published) layout as the organiser's template. Zone references are removed. Returns `{id, name, width_m, height_m, element_count, created_at}` (201) |
| GET /venue-templates | O, P1 | The organiser's own templates, by name |
| GET /venue-templates/{template_id} | O, P1 | The summary plus `grid_increment_m` and `elements` |
| DELETE /venue-templates/{template_id} | O, P1 | 204 |
| POST /events/{event_id}/venue/apply-template | O, P1 | {template_id, expected_draft_revision}; replaces the draft with a copy of the template in which every element has a new id. Same reply as saving a draft. Same stage rules and stale-revision check as saving a draft |

Template names are unique per organiser, ignoring case (409 `DUPLICATE_NAME`); at most 50 per organiser (409 `TEMPLATE_LIMIT`); a source event without a layout returns 409 `NO_LAYOUT`. Templates are private: another organiser's template or event returns 404.
`rotation_deg` is now any number from 0 up to 360 with at most 2 decimals; 360 or more, negative or finer values return 422. Existing 0 and 90 layouts behave exactly as before.

### Plain reasons for schedule changes
Fixed sentences chosen from the stored codes; no AI is involved and the codes are still returned.

| Where | Field |
|---|---|
| Every schedule assignment (proposal, published, vendor view) | `explanation`: why the slot is empty or stale, otherwise null |
| Every entry of a proposal's `diff` | `explanation`: for example "Moved from Bay B1 at 10:00 to Bay B2 at 10:40 because the loading bay is closed." |
| Schedule jobs | `cause_text`: what triggered the replan, null for a first plan |
| `PLAN_STALE` and `SCHEDULE_UPDATED` notifications | `payload.message` carries the same reason |

Times in sentences are in the event's time zone. An unknown code reads "the event plan changed".

### Live updates (polling)
| Method & route | Role | Input / output |
|---|---|---|
| GET /events/{event_id}/updates?since={cursor} | O, V, H | `{cursor, changed, planning_revision, stage, published_schedule_id, unread_notifications, server_time, poll_after_seconds}` |

The client keeps the last `cursor` and asks again every `poll_after_seconds` (5). When `changed` is true it reloads what is on screen; when false there is nothing to do. The cursor is opaque. Without `since`, `changed` is true. This is polling, not real-time push; it follows the same ownership rules as every other event route (another event returns 404).

An `Idempotency-Key` is scoped to one caller, one event and one route: the same key used on another event is a new request.
