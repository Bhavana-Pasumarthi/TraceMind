# Authentication service configuration failures
<!-- failure_class: restore_auth_config -->

## Symptoms

Requests fail at the user-facing authentication boundary with 401 responses.
Look for repeated `AuthConfigurationError` events and check the auth-enabled
setting and recent configuration changes.

## Response

Verify the authentication configuration source and restore the last known good
setting through the normal change process. Confirm that valid requests return
success and invalid credentials remain rejected. Do not disable authentication
as a workaround.
