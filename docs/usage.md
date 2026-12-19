# Using TraceMind

## 1. Start it

Create `.env` from `.env.example`, start Docker Desktop, then follow the
database migration and Compose startup steps in the repository README. Open
<http://localhost:5173> after the backend health indicator shows the database
is connected.

## 2. Create a demo incident

Use **Simulate a scenario** to choose one of the failure modes and click **Run
simulation**. TraceMind runs a deterministic request chain and persists its
incident plus log, span, and metric data. Healthy traffic can also be recorded
without creating an incident.

## 3. Investigate

Select the incident and click **Investigate incident**. The workflow searches a
bounded incident window, correlates the affected service with its request
chain, and retrieves matching runbooks. Read each ranked hypothesis with the
evidence IDs beside it. `FACT` entries are captured telemetry; `REFERENCE`
entries are retrieved knowledge text.

## 4. Approve a proposed action

TraceMind offers only fixed catalog actions. Review the rationale, risk, and
rollback text. Enter your name and click **Approve remediation** to record the
human approval in the database. The API will reject validation until that
approval exists.

## 5. Validate, then resolve

Click **Validate in simulator**. The backend sends the approved action ID to the
isolated worker, which reproduces the baseline symptom and runs the fixed
scenario configuration. Inspect failure counts and latency before/after. If
the evidence supports recovery, click **Mark resolved**.

Validation is a sandboxed simulator check; it does not modify a real service or
automatically close the incident.

## 6. Add knowledge

Click **Index starter runbooks** to load the checked-in operator guides. Add
your own runbook with `POST /api/knowledge/runbooks`, or a sanitized historical
incident with `POST /api/knowledge/historical-incidents`. Search the index via
`GET /api/knowledge/search?q=...`. Never use secrets or customer data in demo
documents.

## 7. Try the benchmark

Run `docker compose run --rm backend python scripts/evaluate.py` to create and
investigate the three benchmark failures. This writes demo records into the
configured database. Use a disposable local database if you want to rerun it.

## API write token

Local development is open for localhost use. For non-development environments,
set `API_ACCESS_TOKEN` and a JSON-array `CORS_ORIGINS` in `.env`. The UI will
show a token field and keep the entered token in that browser's local storage.
The current shared token is for a private demo, not multi-user production
identity.
