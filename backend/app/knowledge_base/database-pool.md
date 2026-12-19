# Database connection pool pressure
<!-- failure_class: increase_db_pool_size -->

## Symptoms

Requests fail at the persistence boundary with `DatabaseConnectionTimeout`,
often alongside an elevated wait queue, high connection use, and downstream
503 responses.

## Response

Check connection acquisition timeouts, pool utilization, queue length, and
database capacity together. Increase the configured pool only after confirming
the database can accept the additional connections. Re-run representative
concurrent traffic and compare errors and latency before closing the incident.
