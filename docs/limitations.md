# Current Limitations

- **Root-cause analysis is rule based.** LangGraph orchestrates bounded, deterministic stages; the workflow does not call an LLM. It is reproducible, but only recognizes the signatures currently implemented for the simulator.

- **Benchmark scope is narrow.** The investigator scores 30/30 on 10 seeds of each of three injected failures, versus 20/30 for a naive error-count baseline and 10/30 for the majority class (see [`evaluation.md`](evaluation.md)). The rules were written against these scenarios and seeds vary timing, not the failure mechanism, so this is not evidence of production incident accuracy.

- **Run isolation relies on simulated time.** Each (scenario, seed) pair runs on its own simulated day, and seeds that differ by a multiple of 20,000 share a day. Investigations select telemetry by time window rather than by an explicit run ID, so real deployments would need an incident or run identifier on every telemetry row.

- **Simulator trace IDs repeat across runs.** They are counters, so a run is identified by trace ID plus start time when deduplicating.

- **The time budget is cooperative.** Stages check the deadline between steps and each SQL statement is capped, but a single stage already running is not interrupted mid-computation. Idempotency keys are stored per incident and never expire.

- **Similar incidents means the same diagnosed fix.** It is deterministic and explainable, not an embedding or text-similarity ranking.

- **Production Compose is smoke-tested only in CI.** `scripts/smoke_prod.sh` checks health, non-root users, authentication, and end-to-end validation, but requires Docker. It has not been run manually as part of the current project validation.

- **Knowledge embeddings are feature hashes.** They are repeatable and stored in pgvector but are not learned semantic embeddings. Retrieval quality has not been measured on a judged relevance set.

- **Simulator metrics are synthetic estimates.** CPU and memory are derived from scenario workload and captured request counts, not collected from the Docker host.

- **Validation is simulated.** The hardened worker reruns fixed in-process ASGI scenarios in its own container; it does not patch or run a customer's service repository or deploy changes.

- **Approver identity is lightweight.** Non-development write operations use a shared bearer token and record the operator-entered name. This is not a multi-user identity provider.

- **Local development CORS is permissive.** `allow_origins=["*"]` is enabled only in development. Configure an explicit `CORS_ORIGINS` JSON array for other environments.

- **Simulator pool is a semaphore.** The payment service models database pool contention with `asyncio.Semaphore`; it does not use a real connection pool.

- **Dashboard is a local workspace.** There are no organizations, roles, notifications, or multi-tenant isolation.

The current local database schema and migration chain have been validated. Backend and simulator tests, frontend tests, and the frontend production build have passed. Production deployment has not yet been performed.