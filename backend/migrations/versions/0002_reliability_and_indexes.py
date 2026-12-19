"""reliability columns, concurrency guards and query indexes

Revision ID: 0002_reliability_indexes
Revises: 0001_initial_schema
Create Date: 2026-12-18

Additive only; every step is reversible.

* incidents.simulation_seed: the validation seed is stored, not parsed from the title.
* investigations.idempotency_key + two partial unique indexes: a retried request with
  the same key returns the original investigation, and the database itself refuses a
  second RUNNING investigation for one incident, whatever the application does.
* runbooks / historical_incidents.failure_class: explicit retrieval tag instead of
  guessing from document text.
* Indexes for the foreign-key lookups the investigation and dashboard paths use.
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_reliability_indexes"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

STARTER_RUNBOOK_CLASSES = {
    "Authentication service configuration failures": "restore_auth_config",
    "Database connection pool pressure": "increase_db_pool_size",
    "Payment dependency latency": "clear_payment_latency",
}

INDEXES = [
    ("ix_incidents_started_at", "incidents", ["started_at"]),
    ("ix_incidents_service_id", "incidents", ["service_id"]),
    ("ix_investigations_incident_started", "investigations", ["incident_id", "started_at"]),
    ("ix_evidence_investigation_id", "evidence", ["investigation_id"]),
    ("ix_evidence_incident_id", "evidence", ["incident_id"]),
    ("ix_hypotheses_investigation_rank", "hypotheses", ["investigation_id", "rank"]),
    ("ix_remediations_hypothesis_id", "remediations", ["hypothesis_id"]),
    ("ix_remediations_investigation_id", "remediations", ["investigation_id"]),
    ("ix_validation_runs_remediation_started", "validation_runs", ["remediation_id", "started_at"]),
]


def upgrade() -> None:
    op.add_column("incidents", sa.Column("simulation_seed", sa.BigInteger(), nullable=True))
    op.add_column("investigations", sa.Column("idempotency_key", sa.String(100), nullable=True))
    op.add_column("runbooks", sa.Column("failure_class", sa.String(100), nullable=True))
    op.add_column("historical_incidents", sa.Column("failure_class", sa.String(100), nullable=True))

    # Backfill: legacy simulator incidents carried the seed only in their title.
    op.execute(
        "UPDATE incidents SET simulation_seed = substring(title from 'seed=([0-9]+)')::bigint "
        "WHERE simulation_seed IS NULL AND title ~ 'seed=[0-9]+'"
    )
    for title, action in STARTER_RUNBOOK_CLASSES.items():
        op.execute(
            sa.text("UPDATE runbooks SET failure_class = :action WHERE title = :title")
            .bindparams(action=action, title=title)
        )

    for name, table, columns in INDEXES:
        op.create_index(name, table, columns, if_not_exists=True)
    op.create_index(
        "uq_investigations_incident_idempotency_key",
        "investigations",
        ["incident_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_investigations_one_running_per_incident",
        "investigations",
        ["incident_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )


def downgrade() -> None:
    op.drop_index("uq_investigations_one_running_per_incident", table_name="investigations")
    op.drop_index("uq_investigations_incident_idempotency_key", table_name="investigations")
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
    op.drop_column("historical_incidents", "failure_class")
    op.drop_column("runbooks", "failure_class")
    op.drop_column("investigations", "idempotency_key")
    op.drop_column("incidents", "simulation_seed")
