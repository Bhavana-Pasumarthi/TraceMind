# TraceMind Architecture

TraceMind is a local-first incident investigation and remediation validation workspace. Its investigation workflow is deterministic and explainable: ranked root-cause hypotheses reference persisted evidence, retrieved runbook content is clearly distinguished from operational facts, and remediation is restricted to a reviewed action catalog requiring human approval before validation.

## Running Architecture

```mermaid
flowchart LR
    UI["React dashboard"] -->|"HTTP + Bearer token"| API["FastAPI backend"]
    API --> DB[("PostgreSQL + pgvector")]
    API --> SIM["Simulator harness<br/>(deterministic, in-process ASGI)"]
    API --> WF["LangGraph investigation workflow"]
    WF --> DB
    WF --> KB["Offline runbook retrieval"]
    API -->|"approved action ID only"| VAL["Isolated validation runner<br/>(internal network, no DB, read-only)"]
    CI["CI: ruff, mypy, tests,<br/>benchmark gate, production smoke"] -.-> API
```

The validation worker is non-root, read-only, resource-limited, and has no database credentials or host mounts. It runs on an internal Docker network shared with the backend.

Its API accepts only three predefined action IDs. For an approved action, it reproduces the simulator failure and checks the result after applying the corresponding predefined configuration change. It does not execute arbitrary shell commands, repository code, or user-supplied scripts.

## Investigation Stages

1. **Orchestrator:** Defines the investigation collection window, covering five minutes before and fifteen minutes after the incident start, with row limits to keep queries bounded.
2. **Evidence collector:** Collects logs, metrics, traces, and deployment information for the affected service and stores source-linked evidence snapshots.
3. **Evidence correlation:** Examines the request chain for matching error signatures, queue pressure, and slow spans.
4. **Knowledge retrieval:** Retrieves relevant runbooks and historical incidents. Retrieved reference content is stored as `evidence`, separately from operational `fact` rows.
5. **Root-cause analysis:** Applies explicit signature rules to rank hypotheses and cites persisted evidence IDs. The investigation does not read `incidents.scenario_id`.
6. **Remediation:** Proposes reviewed, named actions with risk and rollback guidance. Approval records an operator name and timestamp.
7. **Validation:** Invokes the isolated worker to reproduce the symptom and check whether the approved configuration change resolves it. Validation results are stored for audit and review.

The operational investigation path does not require an external LLM or API key. The current investigator is intentionally rule-based. The evaluation process accesses simulator ground-truth labels only after an investigation has finished.

### Workflow Graph

```mermaid
flowchart TD
    A["Scope window<br/>-5 / +15 min"] --> B["Collect affected-service facts"]
    B --> C["Correlate request chain"]
    C --> D["Retrieve runbooks<br/>(tagged failure classes)"]
    D --> E["Rank hypotheses<br/>(cite evidence IDs)"]
    E --> F["Propose fixed-catalog remediation"]
    A -.->|"deadline passed"| T["InvestigationTimeout"]
    B -.->|"deadline passed"| T
    C -.->|"deadline passed"| T
    D -.->|"deadline passed"| T
    E -.->|"deadline passed"| T
    T --> X["Run marked failed,<br/>incident reopened, HTTP 504"]
```

### One Investigation Request

```mermaid
sequenceDiagram
    participant U as Client
    participant API as FastAPI
    participant DB as PostgreSQL
    U->>API: POST /incidents/{id}/investigations (Idempotency-Key)
    API->>DB: Check whether key was already used for this incident
    alt Key already used
        DB-->>API: Original investigation
        API-->>U: 200 + idempotent_replay
    else New key
        API->>DB: INSERT investigation (status running)
        alt Another investigation already running
            DB-->>API: Unique-index violation
            API-->>U: 409 conflict envelope
        else Investigation started
            API->>API: Execute graph (check deadline between stages)
            API->>DB: Persist evidence, hypotheses and remediations
            API-->>U: 201 investigation
        end
    end
```

### Investigation Lifecycle

```mermaid
stateDiagram-v2
    [*] --> running: Request accepted
    running --> completed: All stages finish
    running --> failed: Error or timeout
    running --> failed: Stale run exceeds recovery threshold
    completed --> [*]
    failed --> [*]
```

A stale `running` investigation older than twice the configured investigation timeout is marked failed, allowing subsequent attempts rather than leaving the incident permanently blocked.

### Core Data Model

```mermaid
erDiagram
    INCIDENTS ||--o{ INVESTIGATIONS : "has"
    INCIDENTS ||--o{ EVIDENCE : "scopes"
    INVESTIGATIONS ||--o{ EVIDENCE : "records"
    INVESTIGATIONS ||--o{ HYPOTHESES : "ranks"
    HYPOTHESES ||--o{ REMEDIATIONS : "proposes"
    REMEDIATIONS ||--o{ VALIDATION_RUNS : "verified by"
    SERVICES ||--o{ INCIDENTS : "affected"
    RUNBOOKS }o--o| SERVICES : "about"
    INCIDENTS {
        bigint simulation_seed "validation replay seed"
    }
    INVESTIGATIONS {
        string idempotency_key "unique per incident"
        enum status "one running per incident"
    }
    RUNBOOKS {
        string failure_class "explicit retrieval tag"
    }
```

## Reliability Guarantees

| Concern | Mechanism |
|---|---|
| Investigation timeout | `INVESTIGATION_TIMEOUT_SECONDS`, default 60 seconds. Workflow stages check the shared deadline, and SQL statement timeouts are bounded by the remaining budget. A timeout fails the investigation and returns HTTP 504. This is a cooperative deadline, not a guarantee that every possible blocking operation is forcibly interrupted at the exact deadline. |
| Retried request | The `Idempotency-Key` header allows the same key on the same incident to return the original investigation instead of starting another run. |
| Concurrent starts | A partial unique index permits only one `running` investigation per incident. A competing request receives HTTP 409, including when multiple API processes are involved. |
| Crashed or abandoned run | `running` investigations older than twice the configured timeout are marked failed so they do not block future attempts. |
| Validation replay | The simulator seed is stored on the incident and used for replay; it is not extracted from the incident title. |
| Retrieval tags | Runbooks and historical incidents carry an explicit `failure_class` for retrieval. |
| Error responses | Errors use a consistent envelope containing `code`, `message`, `request_id`, and optional `details`. |
| Metrics | Fixed histogram buckets and counters use route-template labels to avoid unbounded metric label cardinality. |

## Data Flow

- `POST /api/simulator/runs` executes a named deterministic scenario and transactionally writes its incident, logs, spans, and four metric samples.
- `POST /api/incidents/{id}/investigations` creates an investigation and stores its evidence, ranked hypotheses, and fixed-catalog remediation suggestions.
- `POST /api/remediations/{id}/approve` records explicit human approval.
- `POST /api/remediations/{id}/validate` rejects unapproved actions and stores the isolated validation worker's result in `validation_runs`.

## Component Boundaries

- **PostgreSQL + pgvector:** Source of truth for incidents, telemetry, evidence, hypotheses, approvals, and validation history.
- **Simulator:** Deterministic in-process ASGI services. It does not perform real payment or database operations against external systems.
- **Backend:** Validates inputs and coordinates investigation, persistence, and validation requests. It does not mount the Docker socket.
- **Validation worker:** Runs predefined validation actions without database credentials or access to the host Docker engine.
- **Frontend:** React dashboard served by Vite during local development. Secrets are not compiled into the frontend bundle.
- **LangGraph workflow:** Coordinates the investigation stages and their transitions, including deadline checks.

## Ground-Truth Boundary

The simulator maintains scenario labels for benchmark evaluation. The ingestion layer stores a scenario ID on the incident so that the evaluation process can identify the expected scenario later.

Investigation queries do not select or use `incidents.scenario_id` to generate hypotheses. The benchmark separates label and service hints from the operational investigation input, obtains the predicted action first, and reads the expected remediation only afterward for evaluation.

This separation helps prevent the investigation workflow from using simulator ground truth to produce its predictions.