# Security posture

## Write access

- Local development mode is open for localhost use. Do not expose it directly
  to the internet.
- Outside development, the backend refuses to start unless `API_ACCESS_TOKEN`
  is configured. API data routes require an exact bearer-token match; only the
  health check remains public.
- Configure `CORS_ORIGINS` with the frontend origin as a JSON array. The
  frontend keeps the token in browser local storage only when an operator
  enters it; it is not compiled into the JavaScript bundle.
- The approval record stores the operator-provided name and timestamp. This is
  a lightweight local-workspace audit trail, not an enterprise identity
  provider or non-repudiation system.

## Validation boundary

- Remediation is limited to three named action IDs and never accepts command
  strings, code, container names, or arbitrary setting keys.
- A database approval record is required before validation starts.
- The validation worker runs as a non-root user, with a read-only filesystem,
  dropped Linux capabilities, no database credentials, no host mounts, no
  Docker socket, an internal-only network, a process limit, and a memory cap.
- It simulates predefined workload scenarios and never changes the host or a
  user's real service configuration.

## Data and model boundaries

- Database credentials are loaded from `.env`; `.env` is ignored by Git. Do
  not commit live credentials.
- Runbooks and historical incidents are stored as retrieved data. Current
  investigation is deterministic and has no LLM prompt surface.
- Investigation code does not query benchmark ground-truth labels.
- Metrics derived by the simulator are explicitly marked as estimates; they
  are not host measurements.

## Before any public deployment

Use TLS, unique and rotated operator credentials, a managed secret store,
backups and restore tests, database least-privilege roles, rate limits, audit
retention, dependency scanning, and a reviewed CORS allowlist. The current
single bearer token is intended for a private portfolio/demo environment, not
multi-user production identity.
