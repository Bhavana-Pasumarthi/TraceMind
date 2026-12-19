"""
Single runnable entrypoint for all four simulated services — which one
starts is chosen by the SERVICE_NAME env var. One shared image/Dockerfile
for all four (see simulator/Dockerfile) rather than four near-identical
Dockerfiles, since the only difference between them is which app module
loads and which port it binds.

Usage:
    SERVICE_NAME=order-service PORT=8001 python -m simulator.run
"""

import os

import uvicorn

SERVICE_MODULES = {
    "user-service": ("simulator.services.user_service", "app", 8000),
    "order-service": ("simulator.services.order_service", "app", 8001),
    "payment-service": ("simulator.services.payment_service", "app", 8002),
    "inventory-service": ("simulator.services.inventory_service", "app", 8003),
}


def main() -> None:
    service_name = os.environ.get("SERVICE_NAME")
    if service_name not in SERVICE_MODULES:
        raise SystemExit(
            f"SERVICE_NAME must be one of {list(SERVICE_MODULES)}, got {service_name!r}"
        )
    module_path, attr, default_port = SERVICE_MODULES[service_name]
    port = int(os.environ.get("PORT", default_port))
    uvicorn.run(f"{module_path}:{attr}", host="0.0.0.0", port=port, factory=False)


if __name__ == "__main__":
    main()
