# StallFlow — coding agent instructions

Team Cold Start | Frozen product scope v1 | 17 December 2026

## Mission and authority

Build the backend of StallFlow, a web-based festive-event operations platform, and expose the documented capabilities, including geometry for the drag-and-drop venue builder.

Frontend work is allowed in two forms only:
- **Test client (now):** a basic, unstyled page for exercising implemented backend features locally. Plain HTML and JavaScript with no build step, in `test-client/`. It covers only what the backend already does, is not the product UI and is not deployed to production.
- **Final frontend (later):** built from the design document the team provides. Do not start it, or invent its visual design, before that document is given. The API contract wins where the design disagrees.

Read this file first. Then read only the relevant specification sections for the task.

| Document | Authority |
|---|---|
| `docs/PRD.md` | Product requirements, roles, state transitions, priorities and business rules |
| `docs/ARCHITECTURE.md` | Chosen stack, AWS deployment, data model, security, optimisation design |
| `docs/API_CONTRACT.md` | Versioned API, payloads, errors and integration |
| `docs/IMPLEMENTATION_PLAN.md` | Task order, acceptance checks and definition of done |
| `README.md` | Project orientation and setup instructions; update it to reflect commands that actually work |

If specifications conflict, flag the conflict and resolve it with the team before changing the contract. Never invent requirements, third-party API responses, AWS resources, credentials, benchmark results, user data or successful deployments. Mark unimplemented features clearly.

## Locked technical decisions

- Python 3.12, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2, psycopg 3, Alembic, PostgreSQL 16, Google OR-Tools CP-SAT, pytest, uv (locked dependencies), Ruff.
- Modular monolith plus a small database-backed scheduling worker from the same backend codebase. REST JSON under `/api/v1`; polling for live updates.
- AWS: EC2, RDS for PostgreSQL, Cognito User Pool, CloudWatch; IAM, VPC/security groups and EBS for infrastructure. Docker Compose, Caddy, GitHub Actions. Local PostgreSQL in Docker for development; production RDS preferred. See architecture for fallback and optional services.
- Cognito access token for organisers; event-scoped, expiring, one-time invitation tokens exchanged for server-side sessions for vendors and volunteers.
- PostgreSQL is the source of truth. Use transactions, constraints, event-scoped authorization and optimistic revisions. Never trust a role, owner, ID or event supplied by the caller without server verification.
- All times are timezone-aware UTC in storage and ISO 8601 over the API. Events default to Asia/Kolkata. Money is integer INR paise. Geometry is in real-world metres.
- No actual payments, automated phone calls, GPS tracking, visitor marketplace, post-event tear-down, extra microservices or AI-based scheduling. Premium bids are simulated; optimisation is deterministic mathematical logic, not an LLM.
- Use only synthetic demo data. Never commit tokens, AWS keys, passwords, production data, or secret-bearing configuration. Do not hard-code live secrets or log invitation/session tokens.
- Preserve genuine Git history during the hackathon; credit libraries and disclose AI coding tools used in the final write-up. Keep the submitted code public by the deadline.

## Mandatory execution and review policy

Follow the eight P0 local tasks in the implementation plan, **one approved task per execution**. Start with Task 1 only unless the human has explicitly approved another task. Never implement the entire P0 or project at once. At each checkpoint, provide exact local verification commands, example API requests, actual test results and limitations; stop and wait for human approval. Fix review findings within the same task. P1 features also require individual approval.

Develop and test locally first. No AWS credits, live AWS credentials or provisioned AWS resources are required during local development. Use Docker PostgreSQL and the restricted development-only identity adapter described in the plan; production must reject local identity fixtures and require real Cognito. Do not provision AWS or run live deployment until the approved release gate after local verification. Seek explicit approval before incurring costs.

## How to implement a task

1. Locate its requirement and API contract. Confirm acceptance criteria.
2. Inspect existing code/tests before creating or changing a module. Extend existing abstractions; avoid duplicating them.
3. Build the smallest complete vertical slice that satisfies the contract. Include migration and tests when database behaviour changes.
4. Enforce ownership, state transitions, input constraints and concurrency in the backend; do not rely on client-side checks.
5. Run relevant tests, then the full suite if practical. Verify the OpenAPI contract and update docs if the team approves a change.
6. Report actual results, blockers and any unimplemented behaviour. Do not claim tests or deployment passed unless they were executed.

Use feature flags or explicit unavailable responses for deferred functionality. Never silently turn a fixture into a production substitute.

## Suggested commands (once scaffold exists)

- `docker compose up -d db`
- `uv run alembic upgrade head` (from backend with its environment configured)
- `uv run pytest -q` (from backend)
- `uv run ruff check . && uv run ruff format --check .` (from backend)
- `uv run uvicorn app.main:app --reload` (from backend)

These commands are the intended contract for the initial scaffold, not claims that files already exist. If tooling changes, keep README and this file consistent.

## Safety and correctness

Never perform destructive database operations or AWS provisioning without explicit team authorisation. Apply migrations to a dedicated environment first. An optimisation plan must be validated against current operational state before publication or execution. Never send a vendor to an occupied or closed bay. Escalate physical emergencies to on-site staff; software does not certify venue safety.
