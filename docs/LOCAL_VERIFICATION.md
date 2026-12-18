# Local verification and benchmark evidence

Everything here ran on a developer laptop against Docker PostgreSQL. No AWS account, credential
or resource was used. Numbers below were produced by the commands shown; nothing is estimated.

## 1. Run it from a clean checkout

```bash
cp .env.example .env
docker compose up -d --wait db
cd backend
uv sync
uv run alembic upgrade head
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
uv run uvicorn app.main:create_app --factory      # API, from backend/
uv run python -m app.worker                        # second terminal: schedules and benchmarks
```

Synthetic data for manual testing: `uv run python -m app.cli.seed --user alice`, and a local login
token with `uv run python -m app.cli.dev_token --user alice`.

## 2. What the automated checks cover

| Area | Where |
|---|---|
| Health, errors, configuration, database, worker | `tests/integration/test_api.py`, `test_database.py`, `tests/unit/test_config.py` |
| Sign-in, events, invitations, stage rules | `test_auth.py`, `test_events.py` |
| Venue builder and publishing | `test_venue.py` |
| Vendors, helpers, stall allocation | `test_participants.py`, `test_allocation.py`, `tests/unit/test_matching.py` |
| Unloading schedules and the solver | `test_scheduling.py`, `tests/unit/test_solver.py` |
| Live operations, disruptions, replans | `test_operations.py` |
| Volunteer assistance | `test_assistance.py` |
| Analytics and benchmark | `test_analytics.py`, `tests/unit/test_benchmark.py` |
| Restarts and migrations | `test_recovery.py` |
| One whole event, setup to close | `test_end_to_end.py` |

Result of `uv run pytest -q` on this branch: **245 passed**. `ruff check` and `ruff format --check`
are clean, and `alembic check` reports no drift between the models and the migrations.

## 3. Restart recovery, migrations and production settings

- A scheduling job or benchmark run left `RUNNING` by a crashed worker is taken up again once its
  lease expires and is finished (`test_recovery.py`). After the attempt limit it is marked `FAILED`.
- Every migration can be undone to an empty database and applied again (`test_recovery.py`).
- `APP_ENV=production` with the local defaults refuses to start: it rejects `DEV_AUTH_*`, a
  non-https `PUBLIC_ORIGIN`, a short `SESSION_SECRET` and missing Cognito settings
  (`tests/unit/test_config.py`).

## 4. Benchmark: first come first served vs the solver

Command (no database needed; about 20 seconds a seed):

```bash
cd backend
uv run python -m app.cli.benchmark --seeds 1 2 3 4 5 --out ../docs/benchmark-results
```

Raw output for every seed, including each vendor's slot under both policies, is in
[benchmark-results/](benchmark-results/). Running seed 1 again produced a byte-identical file.

**Scenario (`DEFAULT`).** 60 synthetic vendors with arrival times spread over the first five
eighths of the load-in window, 10 to 40 minute unloads, 20 to 60 minute setups, 0 to 2 helpers each
and three vehicle types. 3 loading bays (not all take every vehicle), 8 helpers (two start late),
load-in cutoff at minute 480, opening at minute 540. At minute 180 the first bay closes for 90
minutes and each policy replans: work already begun stays, everything else is planned again.

**Fair comparison.** Both policies get identical inputs, and every plan from both is checked by the
same independent validator. No plan in these runs had a violation. The solver runs with one worker,
a fixed random seed and a deterministic time budget of 5 seconds (OR-Tools 9.15.6755).

| Metric (mean of 5 seeds, after the replan) | FCFS | Solver (CP-SAT) | Seeds the solver was better / FCFS better / tied |
|---|---|---|---|
| Vendors scheduled (of 60) | 54.6 | 56.0 | 4 / 0 / 1 |
| Ready before opening | 54.6 | 56.0 | 4 / 0 / 1 |
| Late among scheduled | 0 | 0 | 0 / 0 / 5 |
| Average wait (minutes after arrival) | 77.94 | 59.28 | 5 / 0 / 0 |
| Longest wait (minutes) | 183.8 | 146.6 | 5 / 0 / 0 |
| Makespan (minute the last vendor is ready) | 523.6 | 518.0 | 3 / 2 / 0 |
| Bay utilisation (%) | 90.26 | 90.25 | 1 / 3 / 1 |
| Vendors whose slot changed on replan | 31.0 | 30.6 | 3 / 2 / 0 |

**What this does and does not show**

- The solver places about 1.4 more vendors, cuts the average wait by about 24% and the longest
  wait by about 20%.
- The longest wait used to be much worse than FCFS (317 minutes against 180). The solver now
  minimises the longest wait before total waiting and starts its search from a first come, first
  served plan.
- The price of that fairness: on a replan the solver now moves about as many vendors as FCFS
  (30.6 against 31.0). The earlier objective moved fewer (23.4).
- The solver finished with status `FEASIBLE`, not `OPTIMAL`, so its numbers are what it found in
  5 seconds, not a proven best.
- Makespan and bay use are about even. Five seeds of synthetic data is a small sample; do not read
  these as a promised production improvement.
- A lighter first draft of the scenario (unloads of 8 to 32 minutes) let both policies schedule all
  60 vendors on time, so it did not separate them. The scenario was made heavier before the final
  runs above; the earlier draft is not part of the evidence.
- Arrival times are treated as known up front for both policies. A real day learns some of them
  later.

## 5. Known gaps

- Premium bidding is built (local only, simulated money). It has no per-vendor rate limit on bids
  yet, and the worker closes an auction within its poll interval, so the organiser may see
  OPEN for a few seconds after the closing time; bids are still refused by the server clock.
- CSV import, QR check-in, venue templates and any-angle rotation are built (local only).
  The QR check-in has no rate limit on scans, and the QR image is made on the server; a real
  scanner app is not part of this backend. Live updates are by polling `/updates` every 5 seconds, not server push. AI extraction is not built.
- The final frontend has not started; a local test page exists only on the developer's machine.
- No AWS resource has been created and no live Cognito sign-in has been tried. The deployment path
  (EC2, RDS, Cognito, CloudWatch, Caddy) is described in `ARCHITECTURE.md` but is untested.
- The benchmark uses a simulated clock and synthetic data only, and refuses events that are not
  marked synthetic.
- Tests that depend on the clock use the real clock, so a very slow machine could rarely fail one.

## 6. AWS configuration placeholders (not real values)

Set these only at the approved release gate, as environment variables or a secrets store, never in
Git. `.env.example` lists the names with empty values.

| Setting | Meaning |
|---|---|
| `APP_ENV=production` | Turns on the production checks above |
| `DATABASE_URL` | RDS PostgreSQL connection string |
| `PUBLIC_ORIGIN` | The https address users open |
| `SESSION_SECRET` | At least 32 random characters |
| `COGNITO_REGION`, `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID` | Organiser sign-in |
