# StallFlow

Team **Cold Start** | AWS Winter Hacks 2026

StallFlow helps organisers of winter fairs, festive markets, college festivals and exhibitions configure venues, onboard vendors, allocate stalls, optimise arrival/unloading schedules, recover from disruptions and coordinate vendor assistance during the event.

The backend is intended to be integrated with a separately designed web application. This documentation package deliberately does not specify a frontend design, frontend framework, UI components, colour scheme or visual styling.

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

- **EC2** runs the backend API and scheduling worker.
- **RDS for PostgreSQL** stores transactional application data.
- **Cognito User Pool** handles organiser identity.
- **CloudWatch** provides monitoring and logs (application log collection configured explicitly).
- **VPC, IAM, security groups, EBS** support network isolation, permissions and instance storage.

Optional only if a later approved requirement needs them: S3 for uploaded files, Bedrock for structured input extraction. Lambda, API Gateway, ECS, SQS, SNS and Kubernetes are not part of the initial architecture.

## Intended repository structure

```text
stallflow/
├── AGENTS.md
├── CLAUDE.md
├── README.md
├── docs/
│   ├── PRD.md
│   ├── ARCHITECTURE.md
│   ├── API_CONTRACT.md
│   └── IMPLEMENTATION_PLAN.md
├── backend/                 # to be implemented
│   ├── app/
│   ├── migrations/
│   ├── tests/
│   ├── pyproject.toml
│   └── Dockerfile
├── docker-compose.yml      # to be implemented
├── .env.example            # placeholders only
├── .gitignore
└── .github/workflows/
```

A basic local test client in `test-client/` is used to check the backend as features are built. The final frontend will be built later from the team's design document. Both integrate only through the REST API.

## Quick start

This package is the initial implementation specification; it contains no executable application yet. Implement the scaffold in the order described in the implementation plan. Once it exists, document the exact install command, local environment variables, database migration, test and seed commands here. Do not insert pretend deployment URLs, credentials or benchmark results.

Intended workflow: start the local PostgreSQL container, apply Alembic migrations, seed synthetic data, run the FastAPI service and run pytest. Use the generated OpenAPI document to verify the implemented API.

## Hackathon submission

Build window: from 17 December 2026, 08:00 IST. Deadline: midnight IST on Sunday 20 December; treat it as 00:00 at the start of that day until confirmed. Publish one public source repository, write-up and a public/unlisted YouTube demonstration under three minutes that shows AWS use. Explain AWS usage, credit external work and disclose the AI coding tools actually used. Avoid committing private vendor information or secrets. Official rules: https://www.wemakedevs.org/aws/winter/rules

## Status

Product scope locked for development; PRD and backend design are the starting specification. No claims of implemented features, measured performance or deployed infrastructure are made by these documents.
