# StallFlow — Implementation Plan

Team Cold Start | Scope v1 | Backend only | Clarified 17 December 2026

## 1. Implementation strategy

Treat this as a short hackathon, not an enterprise rewrite. Implement one end-to-end operational path first; add all locked enhancements in priority order. P0 means essential to the demonstrated product; P1 means planned, but implement once the core is working. P1 does not mean the idea is rejected. Do not sacrifice data integrity, authentication or the working demo to finish a secondary feature.

Read AGENTS.md, PRD.md, ARCHITECTURE.md and the relevant API_CONTRACT.md section before each task. Record completed tasks and changed assumptions here as work advances, using evidence from tests.

### Timeline

- Build window opens 17 December 2026, 08:00 IST. Repository history must fall inside the event dates.
- Submissions close "midnight on Sunday, December 20" IST. The official pages do not say which end of that day, so **treat the deadline as 00:00 IST at the start of 20 December** until the organisers confirm.
- Team target (adjustable): start the AWS release gate no later than 09:00 IST on 19 December.
- Submission: public repository, YouTube demo under three minutes (public or unlisted) that shows AWS use, and a short write-up covering the problem, build, AWS and AI coding tools.
- Sources: https://www.wemakedevs.org/aws/winter and https://www.wemakedevs.org/aws/winter/rules (checked 17 December 2026).

### Open deployment prerequisites (team to provide before the release gate)

| Item | Status |
|---|---|
| Domain or host name for TLS | Open |
| Client origin(s) and where the client is hosted | Open |
| Cognito callback and logout URLs | Open (depend on client origin) |
| AWS credits, account access and region | Open |

## 2. Local-first development and approval gates

**No AWS account, credits, credentials, live services or paid resources are required for P0 development.** Develop and test the complete backend locally using Docker Compose PostgreSQL, FastAPI and a local worker. Keep production configuration, container packaging, Cognito integration and AWS deployment compatibility in mind from the start, without actually provisioning anything.

For local organiser login, use a restricted development-only identity adapter with synthetic identities and signed local test tokens. Exercise the normal authorization and tenancy rules; test Cognito token verification against local test keys/claims. Production must reject local identities, test keys and development configuration and require real Cognito authentication. Vendor/volunteer invites and sessions use their real backend implementation locally.

Apply the following **mandatory human review gate** to each task, including later P1 and deployment:

1. Read the relevant specifications and inspect existing code before changing it.
2. Implement **only the single explicitly approved task**. Never implement the entire P0 in one execution. Do not start the next task or a P1 feature automatically.
3. Run relevant tests and regression tests. Give the team exact commands and example API requests to verify the feature locally.
4. Report changes, actual test results, known limitations and remaining checklist items. Mark only truly finished work complete.
5. Stop and wait for explicit human approval to begin the next task. If review identifies a bug, fix it within the current task and repeat the gate.

Two developers share the repository and API contract. The backend lead coordinates migrations and integration. The other developer may independently integrate completed APIs or work on an explicitly approved isolated task; avoid conflicting shared edits. Keep small branches per task, maintain a runnable synthetic event, and recheck the official hackathon deadline. Start implementation within the permitted build window.

| P0 task | Deliverable | Human verification checkpoint |
|---|---|---|
| 1 | Local backend foundation | Start stack, migrate DB, health and smoke tests |
| 2 | Authentication, event management and roles | Organiser creates event; invitations and isolation verified |
| 3 | Venue builder backend | Save, edit, validate and publish unequal-sized stalls and resources |
| 4 | Participant management and standard allocation | Onboard vendors/volunteers; compatible matching and finalisation |
| 5 | Initial optimisation and schedule publication | Generate, independently validate, publish and acknowledge a plan |
| 6 | Live setup operations and dynamic rescheduling | Check-in, call, unload, delay/replan and safe publication |
| 7 | In-event volunteer assistance | Request, assign, resolve and release volunteers |
| 8 | Analytics, benchmark and full local integration | Complete local end-to-end scenario; regression and deployment readiness |

After all eight P0 tasks are approved, implement P1 premium bidding locally in a separate approved task (and any other P1 enhancements the team chooses). Then deploy the completed, tested local product on AWS at the separate release gate. AWS deployment is still a mandatory P0 release requirement; lack of AWS credits must not block local implementation. Reserve substantial time before the deadline for cloud integration, real Cognito sign-in and troubleshooting. If time runs short, defer remaining P1 enhancements by agreement and deploy the verified P0 product.

## 3. Detailed P0 task checklist

### Task 1 — Local backend foundation (P0)

- [ ] Define Python runtime, `uv` locked dependencies, Ruff lint/format, API app, health endpoints, common errors, settings, database session and transaction conventions.
- [ ] Create Docker Compose local PostgreSQL, backend Dockerfile and worker entrypoint; .env.example with placeholders, .gitignore, Alembic, CI lint/test/build.
- [ ] Create isolated local test database and synthetic seeds with repeatable reset only for test data.
- [ ] Establish local versus production configuration and production fail-closed checks. No AWS services created or called.
- [ ] Acceptance: clean checkout can start DB, migrate, run API/worker, obtain healthy response and execute initial tests. No secret committed.
- [ ] Stop for human review before Task 2.

### Task 2 — Authentication, event management and roles (P0)

- [x] Implement development-only organiser identity adapter as above and production Cognito access-token verifier (unit/integration tests with test keys; actual Cognito service verification deferred to release). Deny invalid signature, issuer, client, token usage and expiry.
- [x] Create minimal vendors and volunteers tables (identity, name, status) for invite and scope tests; Task 4 extends them. Add organiser display name (PATCH /me).
- [x] Local dev-token command for organiser login, and distinct invitation error codes.
- [x] Invite creation, secure one-time redemption, expiry, scoped session, CSRF, revocation and reissue for event-specific vendors/volunteers.
- [x] Event create/list/read/update; revision and stage transitions; timezone and ordering validation. Event ownership verified at every service boundary.
- [x] Role-specific event/participant reads, safe contact policy and audit logging. Use synthetic records until full participant onboarding in Task 4. Events carry the is_synthetic flag.
- [x] Acceptance: two organisers cannot access each other's events; vendor from event A cannot access event B or another vendor; volunteer sees only their own record (assignment visibility is tested in Tasks 5 and 7); invite replay and invalid transitions fail; production rejects local identities.
- [ ] Stop for human review before Task 3.

### Task 3 — Venue builder backend (P0)

- [x] Validate layout drafts and stable element IDs, bounds, dimensions, overlap, uniqueness, zone references and utility/category restrictions. Provide zone create/list/update.
- [x] Support repeated drag/move/resize edits via versioned geometry documents; preserve stable IDs, immutable published versions and planning revisions.
- [x] Publish atomically into derived stalls, loading bays and facilities, validating zone references; bay active flag; runtime bay-hours update; published venue response; freeze geometry after allocation finalisation.
- [x] Acceptance: create layout with different stall sizes, edit positions and sizes, report invalid overlap/bounds on save and block publication, publish and retrieve correct resource geometry. Reject stale draft updates and forbidden changes.
- [ ] Stop for human review before Task 4.

### Task 4 — Participant management and standard allocation (P0)

- [x] Complete vendor/volunteer onboarding, availability, ETA, required space, utilities, vehicle type and unload/setup duration; enforce state and role rules.
- [x] Deterministic seeded maximum-cardinality matching with compatible/unmatched reasons. Preview with manual pins (including reserved stalls), finalise with active unique assignments and explicit acknowledged exclusions. Cancel releases the stall. Editing and acceptance rules for vendor and volunteer details; vendor stall availability in the venue response.
- [x] Leave premium auction implementation for the separately approved P1 task. Standard allocation must function without it.
- [x] Acceptance: unequal sizes and utility requirements work; no two vendors share a stall; no-feasible-stall never assigned silently; stale preview and concurrent finalisation rejected.
- [ ] Stop for human review before Task 5.

### Task 5 — Scheduling and initial publication (P0)

- [x] Build immutable scheduling snapshot from current event revision and published resources.
- [x] Model integer minute intervals, vehicle/bay compatibility, bay availability, vendor duration, setup time, actual ETA/arrival, volunteer shift/availability, named simultaneous helper count and opening deadline.
- [x] Implement bounded CP-SAT using prioritised objective as specified in ARCHITECTURE.md. Return solver status and unresolved vendors; no invented solutions.
- [x] Implement independent validator, metrics calculation, proposed version and base revision. Persist job status, leases, retry/recovery and stale candidate handling in PostgreSQL. Use deterministic solver settings in tests. Job list and published-schedule responses as in API_CONTRACT.md section 12.
- [x] Organiser preview and publish; revision-safe transaction, notifications and vendor acknowledgement of exact plan version.
- [x] Acceptance: repeatable synthetic scenario, no bay/helper overlap or incompatible assignments, arrival guard, infeasibility labelled, atomic publication and stale proposal invalidation.
- [ ] Stop for human review before Task 6.

### Task 6 — Live operations and dynamic replan (P0)

- [x] Operations snapshot, recorded-time corrections and REQUIREMENT_CORRECTION. Vendor no-show and reinstatement. Vendor ETA, check-in, waiting, owner call, confirmed unloading start/end, setup, ready. Server time authority and audit trail.
- [x] Resource occupancy and named helper reservation at call/start; actual release at finish; transactions and partial unique indexes prevent double-booking.
- [x] Disruptions: ETA/absence, bay closure/reopening, volunteer unavailable/return, delay, duration correction, owner retraction. Preserve actual occupancy and frozen active/called assignments.
- [x] Per-assignment validity; revision increases and replan is queued only on material changes (ARCHITECTURE.md section 8); durable coalesced job, propose replan from actual state; diff and reasons/metrics. Owner explicitly approves publication.
- [x] Setup issue reports notify organiser without changing schedule directly.
- [x] Acceptance: completed work preserved; occupied bay and unavailable helper not assigned; stale publication rejected; duplicate mutations safe; on-plan check-in/start/finish queue no replan and leave other calls usable; last safe plan and call guards work.
- [ ] Stop for human review before Task 7.

### Task 7 — In-event volunteer assistance (P0)

- [x] Opening transition records actual opening, preserves history and prevents new unloading schedules.
- [x] Zone contact and primary volunteer; only consented contact revealed, no automatic call.
- [x] Request category/description/priority and helper count; queue if capacity insufficient; assign eligible idle named volunteers or leave pending with reason.
- [x] Priority/helper-count changes, notes, eligible-volunteer list and volunteer task history.
- [x] Start, resolution, cancellation, safe requeue; release resources transactionally, notify participants and record vendor feedback separately.
- [x] Acceptance: vendor views own requests only, volunteers see assigned tasks only, no overlap with existing reservations, simultaneous requests cannot double-book helpers.
- [x] Stop for human review before Task 8.

### Task 8 — Analytics, benchmark and full local integration (P0)

- [x] Setup/ready counts, delays and waiting metrics with explicit denominators; actual vs projected distinct; unresolved vendors, disruptions and plan revisions.
- [x] Analytics response as in API_CONTRACT.md section 12; benchmark run list.
- [x] Reproducible synthetic FCFS vs CP-SAT benchmark using identical inputs and hard constraints; save seed and raw outputs. Compare scheduled count, timely readiness, average waiting, makespan and changes on replan; report regression honestly.
- [x] Run the full local end-to-end scenario and complete regression/test matrix for all implemented features. Verify migration, restart recovery and production configuration validation locally.
- [x] Document runnable local setup commands, actual test/benchmark results, gaps and AWS configuration placeholders.
- [x] Acceptance: no live AWS dependency; core workflow passes from clean checkout and synthetic data; backend ready for optional P1 work and deployment.
- [ ] Stop for explicit human review and approval before P1 or release.

## P1 — Separately approved local enhancements

Premium auction is the first P1 task (built locally; awaiting human review before merge): auction open/close, server-clock deadline, minimum bid and increment, eligibility, one leading bid per vendor, reservation confirmation/decline/expiry and standard fallback. Use simulated premium charges only, transaction locks and idempotency. Test concurrent bids, deadline violations and fallback. Other P1 enhancements are considered independently and require approval. Follow the same stop-and-review gate after each P1 task.

## AWS release gate (mandatory for P0 release; not a ninth local development task)

- [ ] Request/confirm credits and access with the hackathon team. Check region, quotas, estimated usage and spending controls. **Obtain explicit approval before provisioning any services.**
- [ ] Provision approved EC2, private RDS PostgreSQL, Cognito, VPC/security groups, IAM, EBS and CloudWatch. Prepare HTTPS/domain and actual environment configuration. If RDS is unavailable, use the documented EC2 PostgreSQL fallback only with approval.
- [ ] Build/deploy API and worker containers; apply Alembic migrations; configure real Cognito and disable development-only identity mode. Configure CloudWatch retention/log collection and verified access permissions.
- [ ] Run live smoke test for real organiser token, invited vendor session, tenant isolation, layout publish, scheduling worker through publication and live operations. Verify restart recovery and persistence; never run destructive checks on live data.
- [ ] Refresh README with actual AWS services, working commands, known limitations and benchmark results. Secret scan, final demo, public repository and submission per official rules.
- [ ] Stop for review; do not claim deployment passed unless smoke tests were run.

## 4. Test matrix

Use unit tests for pure logic and real PostgreSQL integration tests for transactions, constraints and concurrent requests. SQLite cannot establish PostgreSQL concurrency correctness. Keep tests deterministic with injectable clock and seed; test clock injection disabled in deployed production.

| Area | Required failure cases / invariants |
|---|---|
| Authorization | Wrong JWT issuer/client/expiry; revoked sessions; expired or reused invite; cross-event ID substitution; vendor/volunteer permission escalation; missing CSRF |
| Lifecycle | Invalid order, repeated transition, modifications to finalised geometry, no new schedule once OPEN |
| Geometry | Negative/zero dimensions, rotated out-of-bounds, overlapping physical objects, duplicate code, incompatible utilities or dimensions, stale draft update |
| Allocation | No fit, oversubscription, deterministic seed, manually pinned compatible stalls, stale preview, concurrent finalisation, unresolved vendor exclusion |
| Auction | Below minimum/increment, after-close attempt, concurrent bids, bidder already leading elsewhere, incompatible stall, cancelled bid round, confirmation deadline and fallback |
| Scheduling | Incompatible bay, no helper capacity, closed bay, shift boundary, early/late ETA, all unscheduled, time limit without feasible solution, no invalid overlaps |
| Replan | Active/called freezes, overtime occupying bay, unavailable helper, rapid multiple changes, stale worker result, duplicate job, publication revision conflict |
| Execution | Duplicate check-in, call while occupied/closed, simultaneous calls for one bay/helper, finish before start, repeated finish, premature READY |
| Assistance | No available volunteers, insufficient helper count, simultaneous assignment, reassignment, safe cancellation, feedback vs formal closure, cross-vendor data leak |
| Notifications | Only correct recipients, read not equal acknowledgement, outdated plan acknowledgement, duplicate retries |
| Analytics | Zero denominators, unresolved vendor counts, plan vs actual separation, identical FCFS and optimiser inputs, no fabricated data |
| Deployment | Container restart, database unavailable readiness, DB migration on empty and existing DB, TLS, safe logs, approved CORS origins |

## 5. Demonstration fixture

One fictional winter market with configurable zones, unequal stall footprints, electricity/water requirements, mixed vehicles and loading bays, volunteers with staggered shifts. Seed event times relative to the current time so live operations work against the real server clock; never enable a fake clock in deployment. Use a small human-readable scenario (around 8–12 vendors for walkthrough), and a separate larger seeded benchmark (~60 vendors, 3 bays, 8 helpers).

Demonstrate:
1. Organiser creates event and publishes custom venue.
2. Invited vendors submit requirements and are matched to standard stalls. If the P1 auction is complete and verified, a premium bidder first wins a compatible stall; otherwise the demo shows standard matching only and the auction is reported as unavailable.
3. Organiser schedules all feasible vendors; inspects unresolved cases, previews and publishes.
4. Vendor checks in; organiser calls only when resources are free and confirms unloading.
5. Inject a plausible delay or bay disruption; worker proposes replan preserving active operations. Organiser approves new version; affected vendors receive updates.
6. Finish setup, record opening. Vendor requests additional help; available zone/backup volunteers assigned and task resolved.
7. Show computed benchmark and explain constraints and tradeoffs, not made-up benefits.

## 6. Definition of done

- Requirement implemented using documented stack; API schema, migrations and authorization agree.
- State changes and resource reservations are transactional, validated and auditable.
- Relevant positive, negative and concurrency tests run and pass; documentation reflects real behaviour.
- Full core flow reproducible from synthetic seed against the deployed API.
- AWS usage, limitations and benchmark methodology accurately documented. Any feature not ready is explicitly marked as incomplete, not mocked as successful.
- Frontend work follows AGENTS.md: each task may extend the basic `test-client/` for the features it delivers; the final frontend starts only once the team provides its design document.
