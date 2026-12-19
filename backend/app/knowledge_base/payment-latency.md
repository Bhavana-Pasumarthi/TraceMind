# Payment dependency latency
<!-- failure_class: clear_payment_latency -->

## Symptoms

Payment spans are consistently slow while request status may remain successful.
Compare payment service latency with upstream order and user request spans, then
inspect recent dependency and configuration changes.

## Response

Measure the payment dependency directly, check its queue and recent changes, and
identify whether the delay is injected, internal, or downstream. Remove a known
latency setting only through the approved configuration workflow. Confirm that
payment latency returns to baseline and that the full request chain still works.
