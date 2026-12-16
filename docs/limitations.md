# Limitations

This document records verified limitations of the current implementation.
It should be updated as the project progresses.

## Current implementation status

- **Simulator tests verified locally.** The command
  `py -m pytest simulator/tests -q` completed successfully on Python
  3.13.7 with 7 passing tests in 16.21 seconds. Reusing in-process
  clients removed the per-request setup delay.
- **Simulator Docker path verified.** All four services built and
  started with Docker 29.7.2 / Compose 5.3.1; all health routes passed,
  and a test order completed through the full request chain.
- **Live database migration still unverified.** The existing local
  Postgres volume was initialized with credentials different from the
  example file. A separate fresh-volume check then hit a Docker Engine
  API error while inspecting the pgvector image. Existing database data
  was preserved; rerun the migration check after Docker Desktop is
  responsive and the project's local credentials are loaded.
- **In-memory telemetry only.** The simulator emits structured logs,
  spans, and events during execution. These are not yet persisted to
  PostgreSQL.
- **No backend integration yet.** The simulator is currently exercised
  independently through in-process ASGI requests. Its telemetry is not
  yet connected to the TraceMind backend or database.
- **Simulated database pool.** The payment service uses an
  `asyncio.Semaphore` to model connection-pool limits. It does not use
  a real PostgreSQL connection pool.
- **Known concurrency simplification.** The use of
  `asyncio.wait_for()` around `Semaphore.acquire()` has a rare,
  documented CPython edge case in which a permit may be acquired as
  the timeout fires and not be released. This is acceptable for the
  current simulator but should not be treated as production pool logic.
- **Failure scenarios implemented.** The simulator includes normal
  operation, authentication configuration failure, database pool
  exhaustion, and payment latency scenarios. These are covered by
  the current test suite.
- **Agentic investigation not implemented yet.** There is no
  LangGraph-based investigation workflow or LLM integration yet.
- **Dashboard incomplete.** The full React incident investigation
  dashboard has not been implemented.

## Next validation goals

- Connect simulator telemetry to the backend and PostgreSQL.
- Apply and verify the schema migration using the existing local database credentials.
- Persist and query logs, metrics, and traces.
- Build evidence-based root-cause analysis.
- Add agentic investigation, remediation validation, and the full UI.
