# StallFlow web frontend

Plain HTML, CSS and JavaScript. No build step and no packages.

## Run it locally

Start in the repository root, each long-running command in its own terminal:

```bash
docker compose up -d db
```

```bash
cd backend && uv run alembic upgrade head && uv run uvicorn app.main:create_app --factory --port 8010
```

```bash
cd backend && uv run python -m app.worker
```

```bash
python3 frontend/serve.py 5173
```

Open <http://localhost:5173>. "Organiser sign in" has a local sign-in button.

## Demo data (synthetic)

With the API and worker running:

```bash
cd backend && uv run python ../frontend/demo_data.py
```

It prints one-time vendor and volunteer invitation links. Event times are set relative to when you run it.

## Limits

- `serve.py` and its `/dev/login` are for local use only. Production sign-in (Cognito) is not wired into this frontend yet.
- Camera QR scanning needs a browser with `BarcodeDetector`; pasting the code works everywhere.
