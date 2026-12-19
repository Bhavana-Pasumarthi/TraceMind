# Data Model

The database schema supports the current incident investigation, evidence management, remediation approval, and validation workflows. SQLAlchemy 2.0-style declarative models live in `backend/app/models/`, one file per table. `backend/app/models/enums.py` holds shared enums (log level, severity, incident status, evidence category, etc.) so the same allowed values are enforced consistently across the application and workflow components.

## Tables

| Table | Purpose | Key relationships |
|---|---|---|
| `services` | Reference table for the 4 simulated services | Referenced by almost everything below |
| `users` | Minimal identity, for remediation approval attribution | `remediations.approved_by` |
| `logs` | Application log lines | `service_id` FK; indexed on `(service_id, timestamp)` |
| `metrics` | Per-service numeric samples over time | `service_id` FK; indexed on `(service_id, timestamp)` |
| `traces` | Spans across a request chain | Grouped by `trace_id`; indexed on `(service_id, start_time)` |
| `deployments` | Deploys of a service | `service_id` FK |
| `code_changes` | File-level change metadata | `service_id` FK, optional `deployment_id` FK |
| `historical_incidents` | RAG target: past incidents | `embedding vector(1536)` |
| `runbooks` | RAG target: troubleshooting docs | `embedding vector(1536)` |
| `incidents` | Central row a user investigates | `scenario_id` â€” ground-truth pointer, never read by the agent pipeline |
| `evidence` | Every FACT/EVIDENCE item collected | FKs to `incidents`, `investigations`; `source_type` + `source_ref_id` point at the origin row |
| `investigations` | One row per "Investigate" run | FK to `incidents`; `plan_json` from the Orchestrator |
| `hypotheses` | Ranked root-cause candidates | `supporting_evidence_ids` / `contradicting_evidence_ids` are Postgres arrays of `evidence.id` |
| `remediations` | Proposed fixed-catalog actions | FK to `hypotheses`; `approved_by` / `approved_at` = human-in-the-loop audit trail |
| `validation_runs` | Sandbox validation outcomes | FK to `remediations`; structured `tests_run_json` / `results_json` |

## Design Decisions Worth Defending

- **Metrics are fixed numeric columns, not an EAV/key-value table.**
  Anomaly detection needs real arithmetic on these values; a generic key-value schema would make that slow and awkward. The tradeoff is that adding a new metric type later means a migration â€” acceptable at this project's scope.

- **One Postgres instance with pgvector, not a separate vector DB.**
  Embedding volume (runbooks + historical incidents) is small; this avoids an extra service to run and explain while still demonstrating real vector retrieval. See `docs/architecture.md` for the architecture context and tradeoffs.

- **`evidence.payload_json` denormalizes a snapshot of the source row at collection time**, rather than requiring a join back to `logs` / `metrics` / etc. every time an investigation is rendered. This trades a bit of duplication for simpler, faster reads on the common "show me this investigation" path.

- **`hypotheses.confidence` is explicitly system/model confidence, not ground truth.**
  Ground truth (`incidents.scenario_id` â†’ failure scenario specification) is kept outside the data access path used by the investigation pipeline.

- **Enums are enforced at the schema level** (Postgres `ENUM` types via SQLAlchemy `Enum`), including `evidence.category` (`fact` / `evidence`). The FACT vs. EVIDENCE distinction is a database constraint, not just a convention in application logic.

## Database URL Scheme

`DATABASE_URL` uses `postgresql+psycopg://` (not the bare `postgresql://` scheme shown in the original Phase 1 defaults). The project installs `psycopg[binary]` (psycopg3), and SQLAlchemy needs the driver named explicitly in the URL to select it.

This applies everywhere a DB URL is set: `app/config.py`'s default, `.env.example`, and anything derived from `DATABASE_URL` (for example, `docker-compose.yml`, which passes the environment variable through). Keep this scheme in future changes that touch connection strings.

## Migrations

Alembic is configured in `backend/alembic.ini` and `backend/migrations/`. `migrations/env.py` reads `DATABASE_URL` from `app.config.get_settings()` (the same source the application uses), rather than duplicating it. This keeps migration configuration aligned with the application's database configuration.

`migrations/versions/0001_initial_schema.py` creates the initial 15 tables. It was hand-written to mirror `app/models/*.py` rather than produced by `alembic revision --autogenerate`.

For a fresh local checkout, apply and verify the migration with:

```bash
docker compose up -d db
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend pytest tests/test_migrations.py -q
```

The backend container includes Alembic and the test dependencies, so these checks run on the same Compose network without requiring a separate host Python setup.

Schema changes should use `alembic revision --autogenerate -m "..."`. The current investigation and validation implementation reuses the existing tables, so no additional migration is required for those features.

## Migration 0002: Reliability and Indexes

`0002_reliability_indexes` is additive and reversible. It:

- Adds `incidents.simulation_seed`.
- Adds `investigations.idempotency_key`.
- Adds `runbooks.failure_class`.
- Adds `historical_incidents.failure_class`.
- Backfills the seed from legacy incident titles and tags the starter runbooks.
- Adds foreign-key lookup indexes.
- Adds two partial unique indexes: one idempotency key per incident, and at most one `running` investigation per incident.
