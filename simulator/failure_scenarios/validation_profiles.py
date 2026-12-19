"""Only predefined scenario/configuration pairs are executable in validation."""

VALIDATION_PROFILES = {
    "restore_auth_config": "auth_config_failure",
    "increase_db_pool_size": "db_pool_exhaustion",
    "clear_payment_latency": "payment_latency",
}
