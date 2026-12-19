# Inventory reservation failures

## Symptoms

Order creation fails with an inventory reservation error or an
`InsufficientStock` event. Check stock level, reservation conflicts, and
inventory service health before investigating payment processing.

## Response

Confirm that the requested SKU exists and has sufficient available stock.
Check whether reservations are being released after failed orders and whether
the inventory service is healthy. Do not retry a non-idempotent reservation
without checking its request identifier.
