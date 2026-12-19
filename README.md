# StallFlow

Team **Cold Start** | AWS Winter Hacks 2026

StallFlow helps organisers of winter fairs, festive markets, college festivals and exhibitions configure venues, onboard vendors, allocate stalls, optimise arrival/unloading schedules, recover from disruptions and coordinate vendor assistance during the event.

The web app in [`frontend/`](frontend/README.md) has the organiser, vendor and volunteer screens and works against the backend through the REST API. It runs locally (see its README) and is deployed at https://52-63-50-195.sslip.io.

## Product modules

1. Venue Builder — editable and publishable venue geometry, including varied stall dimensions and utilities.
2. Stall Allocation — compatible standard assignments and optional simulated premium-stall auctions.
3. Logistics Engine — constraint-based initial scheduling and dynamic rescheduling with organiser approval.
4. Vendor Assistance — named zone volunteers, support requests, assignments and resolution after opening.

## Source of truth

- [Agent instructions](AGENTS.md)
- [Claude Code instructions](CLAUDE.md)
- [Product requirements and user flows](docs/PRD.md)
- [Backend architecture, database and AWS](docs/ARCHITECTURE.md)
- [API contract](docs/API_CONTRACT.md)
- [Implementation plan and acceptance criteria](docs/IMPLEMENTATION_PLAN.md)

## Backend stack

Python 3.12 • FastAPI • Uvicorn • Pydantic v2 • SQLAlchemy 2 • psycopg 3 • Alembic • PostgreSQL 16 • Google OR-Tools CP-SAT • pytest • uv • Ruff • Docker Compose • Caddy • GitHub Actions.

## AWS services

Live in `ap-southeast-2` (Sydney): https://52-63-50-195.sslip.io

- **EC2** (one `t3.small`): Caddy for HTTPS, the API and the scheduling worker, with Docker Compose.
- **RDS for PostgreSQL 16** (`db.t4g.micro`, private, encrypted): all application data.
- **Cognito User Pool**: organiser sign-up and sign-in (managed login, PKCE).
- **CloudWatch Logs**: container logs, kept 7 days.
- **Systems Manager Parameter Store**: secrets and settings.
- **VPC, security groups, IAM, EBS, Elastic IP**: network isolation, permissions, disk and address.
- **AWS Budgets**: USD 10 monthly alert.

Limits: one server and a single-AZ database, so no failover and a short outage during updates;
1 day of database backups; images are built on the server, not by CI; Cognito sends at most
50 verification emails a day. Details and teardown: [deploy/README.md](deploy/README.md).

## Repository structure

```text
stallflow/
├── docs/                    # requirements, architecture, API contract, plan
├── backend/
│   ├── app/
│   │   ├── main.py          # builds the FastAPI application
│   │   ├── models.py        # registry of every table, for migrations
│   │   ├── core/            # settings, database, errors, shared helpers
│   │   ├── api/             # health checks and other app-wide routes
│   │   ├── modules/         # one folder per domain: models, schemas, rules, routes
│   │   ├── worker/          # background process (python -m app.worker)
│   │   └── cli/             # local commands: dev token, seed, test reset
│   ├── migrations/
│   ├── tests/
│   │   ├── unit/            # no database needed
│   │   └── integration/     # real PostgreSQL
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/                # web app: plain HTML, CSS and JavaScript, no build step
├── infra/                   # local database initialisation
├── docker-compose.yml
└── .github/workflows/       # CI
```

The product web app is in `frontend/`. It integrates only through the REST API.

## Quick start

Needs Docker, Python 3.12 and uv. No AWS account is needed. Implemented so far: organiser and participant sign-in, events with stage rules, invitations, the venue builder API, vendor and volunteer onboarding, stall allocation, unloading schedules with publish and acknowledge, notifications, and live operations (check-in, calls, unloading start and finish, time corrections, disruptions, automatic replan proposals and setup issue reports), and in-event volunteer assistance (help requests, queueing, manual and automatic helper assignment, notes, requeue and cancel). analytics, a reproducible FCFS vs solver benchmark (results in `docs/LOCAL_VERIFICATION.md`), and simulated premium stall bidding (rules, bids, server-clock close, reservations that the winner or organiser confirms or releases, standard fallback). CSV vendor import, QR check-in, venue templates and any-angle rotation are also built. Plain-sentence reasons for schedule changes and a polling endpoint for live updates are built too. Organiser sign-in with Cognito and the AWS deployment are built. A replan is only a proposal: the organiser reviews and publishes it.

The worker must be running for schedules to be generated (`uv run python -m app.worker`).

From the repository root:

```bash
cp .env.example .env
docker compose up -d --wait db
```

From `backend/`:

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload
```

Then open http://localhost:8000/docs (OpenAPI). For the web app, start the API with `--port 8010`, then run `python3 frontend/serve.py` from the repository root and open http://localhost:5173.

```bash
curl -i http://localhost:8000/api/v1/health/live
curl -i http://localhost:8000/api/v1/health/ready
```

Local organiser login and synthetic data (from `backend/`):

```bash
uv run python -m app.cli.dev_token --user alice
uv run python -m app.cli.seed --user alice
```

Paste the token into the test page, or send it as `Authorization: Bearer <token>`. The seed prints an event, vendor and volunteer id to invite. Organiser login needs the server run with `uv`; the containers have no local login key.

Worker, tests and lint (from `backend/`):

```bash
uv run python -m app.worker
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
```

Tests use the `stallflow_test` database. To drop and re-migrate it (it refuses any other database): `APP_ENV=test DATABASE_URL=postgresql+psycopg://stallflow:stallflow_local@127.0.0.1:5432/stallflow_test uv run python -m app.cli.reset_test_db`.

To run the API and worker in containers instead: `docker compose --profile app up --build` (apply migrations first).

## Hackathon submission

Build window: from 17 December 2026, 08:00 IST. Deadline: midnight IST on Sunday 20 December; treat it as 00:00 at the start of that day until confirmed. Publish one public source repository, write-up and a public/unlisted YouTube demonstration under three minutes that shows AWS use. Explain AWS usage, credit external work and disclose the AI coding tools actually used. Avoid committing private vendor information or secrets. Official rules: https://www.wemakedevs.org/aws/winter/rules

## Status

Product scope locked for development; PRD and backend design are the starting specification. No claims of implemented features, measured performance or deployed infrastructure are made by these documents.
