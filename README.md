# TraceMind

### Agentic Software Reliability & Root-Cause Analysis Platform

**Investigate incidents. Connect evidence. Explain root causes. Validate recovery safely.**

TraceMind is a local-first incident investigation and remediation validation platform. It simulates service failures, captures structured telemetry, gathers supporting evidence, ranks explainable root-cause hypotheses, retrieves relevant runbooks, and validates approved remediation actions in an isolated environment.

The platform combines a React dashboard, FastAPI backend, PostgreSQL with pgvector, deterministic LangGraph orchestration, simulated microservices, and a hardened Docker validation worker.


---

## Demo

[▶ Watch the TraceMind demo](https://drive.google.com/file/d/1nKZi0_PPqrOChdtgL5B5uMy19CnsXXeV/view?usp=drive_link)

## What TraceMind does

TraceMind demonstrates an incident investigation lifecycle, from simulated failure to controlled remediation validation.

| Capability | Description |
|---|---|
| Incident simulation | Generate controlled service-failure and healthy-traffic scenarios. |
| Telemetry collection | Store structured logs, metrics, traces, and incident information. |
| Evidence exploration | Inspect evidence records and their stored payloads. |
| Root-cause analysis | Rank explainable hypotheses using deterministic investigation stages. |
| Knowledge retrieval | Retrieve relevant runbook references and supporting evidence. |
| Investigation history | Review timelines, scores, and previously diagnosed incidents. |
| Human approval | Require explicit approval before a remediation action proceeds. |
| Remediation validation | Validate fixed catalog actions in an isolated Docker worker. |

## Investigation workflow

```mermaid
flowchart TD
    A[Simulated Service Failure] --> B[Incident Creation]
    B --> C[Telemetry Collection]
    C --> D[Evidence Store]
    D --> E[LangGraph Investigation Workflow]
    E --> F[Root-Cause Hypothesis Ranking]
    F --> G[Runbook Retrieval and Recommendations]
    G --> H[Human Review and Approval]
    H --> I[Isolated Remediation Validation]
    I --> J[Validation Result and Investigation History]
```

The investigation stages are deterministic and explainable. The workflow does not require a hosted LLM to perform its core analysis.

For detailed component and data-flow diagrams, see [Architecture](docs/architecture.md) and [Agent Design](docs/agent-design.md).

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React, Vite, JavaScript |
| Backend | Python, FastAPI |
| Workflow orchestration | LangGraph |
| Database | PostgreSQL, pgvector |
| Service simulation | Python-based simulated microservices |
| Validation | Isolated Docker worker |
| Database migrations | Alembic |
| Testing | Pytest, frontend test suite |
| Development and deployment | Docker, Docker Compose |

## Reliability and engineering features

TraceMind includes reliability controls beyond the demonstration workflow.

- **Investigation timeouts:** Configurable investigation time budget, with a default of 60 seconds. Requests exceeding the configured budget return an HTTP 504 response.
- **Idempotent investigation requests:** An `Idempotency-Key` header allows safe retries of investigation creation.
- **Concurrency protection:** Database constraints prevent multiple running investigations for the same incident, including across API processes.
- **Structured error responses:** Consistent error envelopes include an error code, message, request ID, and details.
- **Request correlation:** `X-Request-ID` supports tracing requests across API responses and logs.
- **Bounded metrics:** Prometheus metrics use fixed histogram buckets and route templates to avoid unbounded label growth.

See [Architecture](docs/architecture.md), [Data Model](docs/data-model.md), and [Security](docs/security.md) for implementation details.

## Run TraceMind locally

### Prerequisites

- Docker Desktop
- Docker Compose
- Git

### Quick start

Clone the repository:

```bash
git clone https://github.com/Bhavana-Pasumarthi/TraceMind.git
cd TraceMind
```

Create your local environment file:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Start the demonstration:

```bash
make demo
```

The demo target builds and starts the stack, applies database migrations, runs a database pool-exhaustion scenario, investigates the resulting incident, records human approval, and validates the remediation in the isolated worker.

You can also use the individual Makefile targets:

```bash
make help
```

### Start services manually

Start PostgreSQL and the validation worker:

```bash
docker compose up -d db validation-runner
```

Apply database migrations:

```bash
docker compose run --rm backend alembic upgrade head
```

Build and start the application:

```bash
docker compose up --build -d
```

Open the application:

| Resource | URL |
|---|---|
| TraceMind dashboard | http://localhost:5173 |
| FastAPI Swagger documentation | http://localhost:8000/docs |
| Prometheus metrics | http://localhost:8000/metrics |

**Windows note:** If your installation uses the standalone `docker-compose` executable, replace `docker compose` with `docker-compose` in the commands above.

For the full incident-to-validation walkthrough, see [Usage Guide](docs/usage.md).

## Evaluation and testing

The project includes automated backend, simulator, and frontend tests, along with a multi-seed evaluation harness.

The benchmark covers:

- 30 labelled incidents.
- 10 healthy-traffic controls.
- Two comparison baselines.
- Evidence grounding and root-cause evaluation.

Run the benchmark with:

```bash
docker compose run --rm backend python scripts/evaluate.py
```

**Note:** The benchmark writes incidents and investigations to the configured database. Use a disposable database when you need a clean evaluation environment.

The simulator also generates estimated CPU and memory values for demonstration and analysis. These are simulated values, not measurements of the host computer.

### Test results

The latest local verification recorded:

| Test area | Result |
|---|---:|
| Backend and simulator tests | 58 passed |
| Frontend tests | 20 passed |
| Frontend production build | Passed |

These results describe the tested local project version and are not a claim of production deployment validation.

## Security and limitations

The remediation validation worker is designed with isolation in mind:

- Runs as a non-root service.
- Has no database connection.
- Has no host filesystem mount.
- Has no Docker socket access.
- Exposes no public port.
- Accepts only the three action IDs defined in the remediation catalog.

TraceMind is currently a local-first engineering demonstration, not a production incident-management system. Its simulated services, deterministic investigation rules, benchmark scope, and deployment assumptions have limitations.

Read [Security](docs/security.md) and [Known Limitations](docs/limitations.md) before adapting the platform for real infrastructure.

## Project documentation

| Document | Description |
|---|---|
| [Architecture](docs/architecture.md) | System components, architecture, and data flow |
| [Agent Design](docs/agent-design.md) | Investigation stages, inputs, outputs, and trust boundaries |
| [Data Model](docs/data-model.md) | Database models, relationships, and constraints |
| [Evaluation](docs/evaluation.md) | Benchmark methodology, baselines, and results |
| [Usage Guide](docs/usage.md) | Running scenarios and investigating incidents |
| [Security](docs/security.md) | Security controls and deployment considerations |
| [Limitations](docs/limitations.md) | Current limitations and areas for improvement |
| [Changelog](CHANGELOG.md) | Project changes and development history |

## Roadmap

Potential future development areas include:

- Integration with real telemetry and observability platforms.
- More advanced evidence correlation and investigation strategies.
- Broader failure scenarios and remediation validation coverage.
- Production-grade authentication, authorization, and deployment hardening.
- Evaluation against external incident datasets.

These are future directions, not claims about currently implemented functionality.

---

*TraceMind — making incident investigations more explainable, traceable, and safe.*