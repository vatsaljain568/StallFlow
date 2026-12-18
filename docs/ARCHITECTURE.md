# StallFlow — Backend Architecture

Version 1.2 | Team Cold Start | Backend-only specification

## 1. Stack (locked)

| Layer | Choice |
|---|---|
| Language/runtime | Python 3.12 |
| API | FastAPI, Uvicorn, Pydantic v2 |
| Database | PostgreSQL 16 (RDS in deployment, local Docker for development) |
| Data access | SQLAlchemy 2, psycopg 3 |
| Migration | Alembic |
| Scheduling | Google OR-Tools CP-SAT; deterministic matching for allocation; FCFS simulation baseline |
| Auth | AWS Cognito User Pool for organiser; PyJWT with cryptographic/JWKS verification; server-side invite sessions for vendor/volunteer |
| Realtime | REST polling; durable DB-backed background scheduling worker |
| Packaging | Docker, Docker Compose, Caddy reverse proxy |
| Tests | pytest; FastAPI test client; PostgreSQL integration tests |
| CI/CD | GitHub Actions; lint/test/build image; deploy approved release to EC2 |

Use `uv` with a committed `uv.lock` for dependencies and Ruff for lint and format checks, with versions taken from a tested environment. Do not guess latest versions. Frontend is independently designed and not covered by this file.

## 2. Deployment architecture

```mermaid
flowchart TD
    PLUS[Organiser / Vendor / Volunteer clients]
    COG[Amazon Cognito User Pool]
    subgraph AWS[AWS VPC]
      subgraph EC[EC2 - Docker Compose]
        PX[Caddy HTTPS reverse proxy]
        API[FastAPI modular API]
        WK[Scheduling worker - same backend codebase]
        PX --> API
      end
      DB[(Private RDS PostgreSQL)]
      API --> DB
      WK --> DB
    end
    CW[CloudWatch logs and metrics]
    CI[GitHub Actions]
    PLUS -->|HTTPS JSON API| PX
    PLUS -->|OIDC organiser login| COG
    API -->|JWKS / token validation| COG
    EC --> CW
    CI -->|approved image build| REG[GitHub Container Registry]
    EC -->|pull approved image| REG
```

Organiser authentication uses Cognito managed login (OIDC authorization code flow with PKCE). The independently built client is responsible for completing the sign-in flow. Vendor and volunteer sessions are issued by the backend after invitation redemption; no Cognito signup for them. Deployment should use HTTPS for all client access.

Prefer same-origin hosting for API and client integration, via a team-owned domain and Caddy TLS; if separate origins are used, configure exact allowed origins, HTTPS, credentialed requests and correct cookie/CSRF policies. No wildcard CORS with credentials. A verified host/domain is a deployment prerequisite; coordinate it explicitly with the team. The session cookie is SameSite=Lax when the client is same-site with the API; a cross-site client needs SameSite=None; Secure with the CSRF and origin checks enforced.

Deployment default: GitHub Actions builds the image and pushes it to GitHub Container Registry; after approval a team member pulls it and restarts the Compose stack on EC2 over the restricted admin access. CI needs no inbound access to EC2 and no AWS keys. Domain, client origin and Cognito callback URL are open prerequisites listed in the implementation plan.

## 3. AWS services and boundaries

| Service | Actual use |
|---|---|
| Amazon EC2 | Runs API container, worker container and reverse proxy; CPU resources for bounded OR-Tools solves. |
| Amazon RDS PostgreSQL | Private transactional DB in same VPC; automated backups as configured. Security group allows PG only from backend EC2 security group. |
| Amazon Cognito | Organiser identity, managed login, valid access tokens. No secrets embedded in public clients. |
| Amazon CloudWatch | Instance metrics; configure agent/log shipping and retention for app/worker logs. Record solve latency/status and errors without sensitive values. |
| IAM | Least-privilege instance role; do not store long-lived AWS keys in code. |
| VPC/security groups | EC2 public HTTPS, admin access restricted; RDS private; DB port never internet-facing. |
| EBS | Persistent EC2 instance storage for deployment and logs as needed. |
| AWS Budgets | Recommended usage alerts; not a hard spending limit. |

Optional: S3 only if uploaded files become necessary; Bedrock only for approved structured extraction (human confirms extracted data, never decides resource assignments). No Lambda, API Gateway, ECS, SNS, SQS, Redis, Kubernetes or additional services needed for initial deployment. RDS fallback: PostgreSQL container on EC2 with durable volume/backups if credits/provisioning block RDS; document actual deployment honestly. CloudWatch application logs require configuration. Confirm quotas, region and credit coverage; tear down unnecessary billable resources after review/approval.

AWS documentation: https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/ec2-rds-connect.html and https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-integrate-apps.html

## 4. Repository and module boundaries

```text
backend/
  app/
    main.py
    config.py
    db.py
    auth/
    events/
    venue/
    participants/
    auction/
    allocation/
    scheduling/
      model.py
      solver.py
      validator.py
      service.py
      worker.py
      benchmark.py
    operations/
    assistance/
    notifications/
    analytics/
    common/
  migrations/
  tests/
    unit/
    integration/
    fixtures/
  pyproject.toml
  Dockerfile
```

Each domain owns its Pydantic request/response schemas, service functions, database queries/models and router. Route handlers validate/authenticate and call services; services own transaction boundaries and business rules. Avoid adding independent microservices. ORM models do not define the public API; map to validated DTOs. Keep optimisation independent of HTTP and database I/O: immutable snapshot in, result out.

## 5. Persistence model

UUID primary keys; server timestamps in UTC, aware datetime. Event IDs on all event-owned rows. Foreign keys/unique indexes enforce event scope, referential and allocation integrity. Money in integer paise, durations in integer minutes; geometry in metres. Use PostgreSQL NUMERIC or validated fixed precision geometry. Never store raw invite/session secrets.

| Table | Main fields/constraints |
|---|---|
| users | id, cognito_sub unique, display_name nullable, created_at; created on first authenticated request |
| events | id, owner_id, name, location, timezone, setup_start_at, load_in_end_at, opening_at, end_at, actual_opened_at nullable, base_fee_paise, arrival_buffer_min, stage, planning_revision, is_synthetic default false (immutable), created_at |
| venue_layouts | id, event_id, version, draft_revision (incremented on each save), status DRAFT/PUBLISHED/SUPERSEDED, width_m, height_m, geometry JSONB, validation_issues JSONB, created_at; unique event/version; one published layout |
| stalls | id (stable layout element UUID), layout_version_id, event_id, code, width_m, length_m (element height_m), utilities, category restrictions, class, zone_id, min_bid_paise nullable; primary key layout_version_id/id; unique layout_version_id/code |
| loading_bays | id (stable element UUID), layout_version_id, event_id, code, allowed_vehicle_types, availability_start/end nullable (null = event setup start/load-in cutoff; runtime-editable), active, zone_id; primary key layout_version_id/id; unique layout_version_id/code; occupied state derived from actual operations |
| zones | id, event_id, name, primary_volunteer_id nullable, backup_volunteer_id nullable |
| resource_unavailability | id, event_id, resource_type BAY/VOLUNTEER, resource_id, start_at, end_at nullable, reason, actor, cleared_at nullable |
| vendors | id, event_id, name, contact, category, required dimensions, required utilities, vehicle_type, eta_at, unload_min, setup_min, helpers_required (requirement fields nullable until completed), notes, status, allocation_preference, checked_in_at, ready_at, status_updated_at, excluded_at nullable, exclusion_reason nullable, created_at |
| volunteers | id, event_id, name, optional consented contact, zone_id, shift_start/end, active, current availability |
| invitations | id, event_id, subject_type VENDOR/VOLUNTEER, subject_id, token_hash unique, expires_at, redeemed_at, revoked_at |
| participant_sessions | id, event_id, subject_type/id, session_hash unique, expiry, revoked_at |
| auctions | id, event_id, status DISABLED/DRAFT/OPEN/CLOSED/CANCELLED, open_at, close_at, confirmation_deadline, min_increment_paise, created_at |
| bids | id, event_id, auction_id, stall_id, vendor_id, amount_paise, created_at, idempotency_key; unique auction/vendor/key |
| bid_leaders | auction_id, stall_id, bid_id, vendor_id, amount; unique auction/stall and auction/vendor (one lead per vendor) |
| allocation_candidates | id, event_id, base_revision, seed, proposed assignments/unmatched JSONB, created_at, expires_at; immutable snapshot |
| stall_allocations | id, event_id, vendor_id, stall_id, source STANDARD/PREMIUM/RESERVED, status RESERVED/CONFIRMED/RELEASED, bid_id nullable, premium_paise; partial uniques for active stall and vendor |
| schedule_versions | id, event_id, number, base_revision, kind INITIAL/REPLAN/MANUAL, status PROPOSED/PUBLISHED/SUPERSEDED/STALE/FAILED, solver_status, input_snapshot JSONB, metrics JSONB, reasons JSONB, created_at, published_at; one published version per event |
| schedule_assignments | id, schedule_version_id, event_id, vendor_id, bay_id nullable, recommended_arrival_at, unload_start/end, estimated_ready_at, classification, unresolved_reason, validity VALID/STALE, stale_reason nullable, acknowledged_at nullable; unique version/vendor |
| schedule_helpers | assignment_id, volunteer_id, event_id (named helper reservations) |
| unloading_operations | id, event_id, vendor_id, bay_id, state CALLED/IN_PROGRESS/COMPLETED/RETRACTED, called_at, actual_start/end, expected_end, plan_version_id; partial uniques for nonterminal bay/vendor |
| active_helper_assignments | id, event_id, volunteer_id, operation_id nullable, assistance_request_id nullable, state RESERVED/ACTIVE/RELEASED, start/end timestamps; unique nonreleased volunteer |
| vendor_reports | id, event_id, vendor_id, kind SETUP_ISSUE/ASSISTANCE_FEEDBACK, assistance_request_id nullable, description, created_at; owner-visible, no automatic state change |
| disruptions | id, event_id, type, actor, affected entity, details JSONB, created_at |
| scheduling_jobs | id, event_id, target_revision, trigger, status QUEUED/RUNNING/DONE/FAILED/STALE, attempts, lease_until, error_code; partial unique event/target_revision among QUEUED/RUNNING |
| assistance_requests | id, event_id, vendor_id, category, description, requested_helpers, priority, state, resolution_note, created_at, started_at, resolved_at |
| assistance_notes | id, event_id, assistance_request_id, actor_type/id, note, created_at; append-only |
| notifications | id, event_id, subject_type ORGANISER/VENDOR/VOLUNTEER, subject_id, kind, payload, created_at, read_at, schedule_version_id nullable |
| benchmark_runs | id, event_id, seed, status, scenario, inputs JSONB, results JSONB, created_at, completed_at |
| audit_events | id, event_id, actor_type/id, action, entity_id, metadata JSONB, timestamp |
| idempotency_records | actor scope, event_id nullable, route, key, request_hash, result, expires_at; unique within scope |

Stall and bay references from allocations, bids, schedules and operations include the layout version in a composite foreign key. After publication the loading_bays row is authoritative for bay hours; geometry holds only the initial values.

Geometry JSON is the editable layout document. Use fixed precision (0.01 metre) coordinates; optional event-level grid increment may be returned as layout metadata to support snap-to-grid, without requiring snap behaviour in the API. Validate bounds and physical collisions after every save, storing the draft with its issues and blocking publication while any remain; temporary client edits are not authoritative. Zones are created through the zones API; layout elements reference their IDs and publication verifies them. On publication, derive/update resource records in the same transaction, referencing stable element UUIDs. Keep old versions for audit. No independent contradictory copies. Freeze final allocation against a published geometry version. All entity operations must verify event membership; use composite foreign keys where helpful. Store minimal contact data, redact logs, expire/delete stale sessions.

## 6. Identity and API boundary

- Organiser: validate access token signature/JWKS, issuer, token_use=access, configured client_id and expiry; derive owner from validated sub. Never trust user-supplied organiser IDs.
- Participant: high-entropy opaque invitation token, hashed in DB, single-use exchange atomically, expiry and revocation checked. Exchange creates expiring opaque session stored hashed and sent in Secure HttpOnly SameSite cookie (local dev exception explicitly configured). Require Origin/CSRF validation for cookie-authenticated mutations; the CSRF token is an HMAC of the session ID with SESSION_SECRET, so it is not stored. Logout revokes session.
- Invitation reissue revokes previous invitation/session as appropriate. Do not expose link secrets via logs, listing or database response.
- Every endpoint resolves role, event ownership/membership and object scope. Return 404/403 without leaking unrelated event details.
- Use same JSON contract for all clients. Poll updated state/notifications every few seconds while active; return last revision/time. Do not claim GPS or real-time push.
- Authoritative server clock determines bid and operations deadlines.

## 7. Stall allocation algorithm

1. Lock confirmed premium assignments and organiser pins (STANDARD or RESERVED) and remove their stalls/vendors from candidates. Reserved stalls are assigned only by pin. Vendors with incomplete requirements are unmatched with REQUIREMENTS_INCOMPLETE.
2. Build a bipartite compatibility graph of confirmed vendors and available standard/returned premium stalls. An edge must satisfy category, utilities and requested dimensions (the requested footprint may fit in either orientation).
3. Use maximum-cardinality bipartite matching with seeded/deterministic random tie-breaking. Record seed for reproducibility. Do not use greedy random allocation.
4. Return matched and unmatched with reason (e.g. no compatible stall or shared capacity shortage).
5. Owner resolves shortages or explicitly excludes vendor; publish atomically with unique active assignment constraints. No revenue-driven allocation for standard users.
6. Never change allocation silently during live operations.

## 8. CP-SAT scheduling engine

### Immutable snapshot

Read one event revision in a short consistent database transaction. Include final allocations, event clock/windows, resource unavailability, vendor ETA/actual check-in and status, durations, bay compatibility/closures, volunteers' shifts/availability, active actual operations, previous published assignments and configured arrival buffer. No external network dependency. Solver inputs use integer minute offsets from a defined event origin; round availability up and durations up conservatively. Persist original times accurately.

Actual arrival replaces estimated ETA after check-in (use true past time). For not-yet-arrived vendors earliest availability is ETA; initial target arrival is no later than unload start, with buffer when feasible, and never before known availability/setup start. Do not advertise precise time if unscheduled.

### Variables and hard constraints

For each eligible, nonterminal, unsatisfied vendor (including HAND_CARRY, which needs a bay listing that type):
- Boolean scheduled flag; optional interval for each compatible bay, shared start/end values and fixed estimated unloading duration. Exactly one bay selected when scheduled, none when unscheduled.
- Optional intervals for eligible helpers sharing same start/end; exactly requested helper count when scheduled. NoOverlap per named helper and bay, including prior locked/actual occupancy. Constrain helper intervals to shift and availability; unavailability represented as exclusions/blocks.
- Start >= max(now for replans, known arrival, load-in start); end <= load-in cutoff and bay availability. No overlap with closure intervals. Only compatible bays.
- Predicted ready = unload end + estimated setup duration. Late setup is permitted and flagged; unloading after cutoff is prohibited. Setup has no separately contended helper resource in the MVP.
- In-progress tasks use actual start and current estimated end; if overdue, keep resource occupied until actual release (use conservative expected remaining interval and continue to flag unavailable for call). Completed records immutable. Called assignments reserved/fixed until owner retracts.
- If hard constraint cannot be satisfied, leave vendor explicitly unscheduled. If actual locked work is physically conflicting, fail proposal and require owner intervention; do not rewrite facts to force feasibility.

### Objectives (lexicographic)

1. Maximise number predicted ready on/before planned opening.
2. Maximise scheduled vendor count (avoids dropping late vendors to reduce wait).
3. Minimise the longest wait of any assigned vendor, counting minutes a checked-in vendor has already waited before a replan.
4. Minimise total waiting proxy: max(0, start − actual arrival or expected/earliest arrival) for assigned vendors.
5. During replanning, minimise changed bays/start times/helper assignments relative to published plan.
6. Minimise makespan (maximum predicted ready time of scheduled work).

The search starts from a first come, first served plan (a hint only; it never overrides an objective).

Use sequential objectives with fixed previous objective optima when proved, or bounded dominance-safe weights. Document actual implementation and time limits. Do not allow arbitrary weights to violate priority. For absent future knowledge, predictions are estimates. If only FEASIBLE found within budget, label it FEASIBLE, never call it mathematically optimal. Set a small bounded solver time budget across all objective stages (SOLVER_TIME_LIMIT_S, e.g. 5s; tune on the synthetic fixture). Tests and benchmarks use one search worker, a fixed random seed and a deterministic time limit, and record the OR-Tools version so results are reproducible. Validate every result independently using current snapshot before publication. Handle INFEASIBLE, UNKNOWN, MODEL_INVALID explicitly; preserve last safe plan and expose unresolved work. Use safe deterministic greedy fallback only if it passes the identical validator and is clearly labelled.

### Dynamic replan and concurrency

- planning_revision counts material plan changes. Before any schedule is published, every plan-input change is material. After publication, each plan-relevant mutation (ETA, check-in, cancellation, no-show, reinstatement, closure, availability, bay hours, deadline, duration, call, start, finish) re-runs the validator over published assignments in the same transaction, and is material only when: an assignment becomes infeasible; projected unload start or ready time slips by more than REPLAN_SLIP_THRESHOLD_MIN (default 10); an on-time assignment becomes late; or freed capacity, a reinstated vendor or a newly waiting vendor could schedule an unassigned vendor. On-plan check-ins, calls, starts and finishes therefore change nothing. Publishing a plan also increments planning_revision but marks nothing stale and queues no job.
- A material change marks affected assignments STALE (with PLAN_STALE notifications), increments planning_revision and enqueues/coalesces one job in the same transaction when allocation is finalised and the event is not OPEN/CLOSED. Initial generation and organiser-requested replans create a job explicitly. Failed or stale jobs may be requested again.
- One worker loop from same codebase claims job using row lock SKIP LOCKED or equivalent transactional claim and short lease. Coalesce stale queued work; avoid concurrent solves for same event. Read snapshot, solve outside DB transaction, then write proposal only if event revision still equals snapshot revision. Retry expired leases with bounded attempts; no silent job loss.
- Proposal version is immutable. Publish in event row transaction: owner check, stage, expected revision (also equal to the proposal's base_revision), proposal status, validator against live state, current lock state (a proposal that conflicts with a called or in-progress operation is rejected); previous published version becomes SUPERSEDED; candidate becomes PUBLISHED; increment planning revision; update safe instructions and notifications in same transaction. Publication itself does not trigger a self-loop.
- If the revision changed or live validation fails, return conflict and mark the proposal stale; queue/reuse a fresh one. Unaffected published assignments remain usable. Call-to-bay does not take planning_revision: under row locks it checks that the assignment is VALID and re-checks availability, status, cutoff and locks. A proposal never authorises an operation.
- Actual call/start/finish transactions lock event and affected bay/helpers/vendor; enforce unique occupied resources. On finish release helpers/bay and transition to SETTING_UP. Replan for material updates, preserve audit.
- A vendor may be called before the planned start if checked in, the planned bay and helpers are free, and the early interval does not push another VALID assignment past the slip threshold. A call uses the planned bay and helpers; substitutions need a published manual proposal.
- Carry acknowledged_at to a new plan version only when bay, times and helpers are unchanged.
- Optional manual schedule adjustment is a candidate with same snapshot and validator; not a bypass.

## 9. Assistance and notifications

Separate planning reservations from active occupancy. Once OPEN, the organiser assigns requests manually or through auto-assign, which picks idle active volunteers in current shift, preferring the vendor's zone primary then backup. No assignment happens automatically on request creation or in the background. Transactionally lock named volunteers, ensure complete requested helper count or leave queue with reason; never falsely report task fulfilled. Pending assignments reserved; active task state prevents double booking. Reassignment/cancellation must release old reservations safely. Use in-app notification rows for changed plans, bid results, call instructions and assistance transitions. Acknowledgement is stored on the schedule assignment, so it is tied to a plan version; notification read state is not acknowledgment.

## 10. Benchmarking and data

Benchmarks run only for events with is_synthetic=true; the worker claims QUEUED benchmark_runs. Implement a discrete-event simulation with deterministic seeded inputs and chronological event stream. Compare feasible FCFS and CP-SAT policies using identical vendor ETAs/durations, capacities, disruptions and observable information at each step; no future knowledge leakage. FCFS selects eligible first arrival and available compatible bay/helpers, respecting same windows and locked tasks. Use same metric definitions, seed and time horizon. Capture completed waits/sample size, on-time percent among included allocated vendors, unscheduled/cancelled counts, max/avg wait, makespan, resource utilisation and revision changes. Demonstrate actual generated values, not illustrative claims. Export JSON/CSV results for evidence.

## 11. Operations and security checklist

- Production config via environment and secret management; no real values in repository.
- Expected variables: DATABASE_URL, APP_ENV, PUBLIC_ORIGIN, COGNITO_REGION, COGNITO_USER_POOL_ID, COGNITO_CLIENT_ID, SESSION_COOKIE_NAME, INVITE_TTL_MIN, SESSION_TTL_MIN, SOLVER_TIME_LIMIT_S, LOG_LEVEL, SESSION_SECRET, CLIENT_ORIGINS, REPLAN_SLIP_THRESHOLD_MIN, and for local/test only DEV_AUTH_ENABLED and DEV_AUTH_PUBLIC_KEY (production refuses to start if either is set). A local-only command (app.cli.dev_token) creates a git-ignored key pair and signs organiser tokens; it is not an HTTP route. Add only if required; .env.example contains placeholders.
- TLS, restricted CORS/CSRF, rate limiting for invite exchange/bids, request size limits and input validation.
- Audit actions without tokens, raw personal details, credentials or bid identities revealed across vendors.
- Health endpoints liveness and DB readiness; structured logs with request ID/event ID, actor type, status, solve time.
- Deploy migrations once before services switch to new schema. Backups, restart-safe job lease and no destructive dev reset on RDS.
- Test with PostgreSQL, not SQLite for concurrency claims. Deployment smoke test and non-sensitive synthetic seed data.
