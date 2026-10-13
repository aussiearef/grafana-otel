import logging
import requests
from threading import Lock
from fastapi import FastAPI, HTTPException
from opentelemetry import metrics
import random

logger = logging.getLogger("storefront")
logger.setLevel(logging.INFO)

meter = metrics.get_meter("storefront.meter")

# ------------------------------------------------------
# Metrics
# ------------------------------------------------------

cart_checkouts = meter.create_counter(
    "cart_checkouts",
    description="Total shopping cart checkout attempts",
    unit="1"
)

# Gauge: current number of active checkouts
active_checkouts = 0
active_checkouts_lock = Lock()


def observe_active_checkouts(options):
    with active_checkouts_lock:
        current_value = active_checkouts

    return [
        metrics.Observation(
            random.randint(3, 10),
            {"channel": "web_store"}
        )
    ]


checkouts_in_progress = meter.create_observable_gauge(
    "checkouts_in_progress",
    callbacks=[observe_active_checkouts],
    description="Number of checkout requests currently being processed",
    unit="1"
)

# ------------------------------------------------------
# Application
# ------------------------------------------------------

app = FastAPI(title="Storefront Service")

ORDER_SERVICE_URL = "http://order-service:8001/orders"


@app.get("/checkout")
def checkout(fail: bool = False):
    global active_checkouts

    labels = {"channel": "web_store"}

    cart_checkouts.add(1, labels)

    with active_checkouts_lock:
        active_checkouts += 1

    logger.info(
        "User initiated checkout in storefront. "
        "Forwarding to Order Service."
    )

    try:
        response = requests.get(
            ORDER_SERVICE_URL,
            params={"fail": fail},
            timeout=3
        )
        response.raise_for_status()

        return {
            "status": "order_placed",
            "storefront": "OK",
            "order_details": response.json()
        }

    except Exception as exc:
        logger.error(
            "Storefront checkout failed: %s",
            str(exc)
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to process order in storefront"
        )

    finally:
        with active_checkouts_lock:
            active_checkouts -= 1