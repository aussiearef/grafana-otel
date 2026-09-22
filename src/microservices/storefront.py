import logging
import requests
from fastapi import FastAPI, HTTPException
from opentelemetry import metrics

logger = logging.getLogger("storefront")
logger.setLevel(logging.INFO)

meter = metrics.get_meter("storefront.meter")
cart_checkouts = meter.create_counter(
    "cart_checkouts_total",
    description="Total shopping cart checkout attempts",
    unit="1"
)

app = FastAPI(title="Storefront Service")

ORDER_SERVICE_URL = "http://order-service:8001/orders"

@app.get("/checkout")
def checkout(fail: bool = False):
    cart_checkouts.add(1, {"channel": "web_store"})
    logger.info("User initiated checkout in storefront. Forwarding to Order Service.")
    
    try:
        # Requests library automatically propagates context headers (traceparent)
        response = requests.get(ORDER_SERVICE_URL, params={"fail": fail}, timeout=3)
        response.raise_for_status()
        return {"status": "order_placed", "storefront": "OK", "order_details": response.json()}
    except Exception as exc:
        logger.error(f"Storefront checkout failed: {str(exc)}")
        raise HTTPException(status_code=500, detail="Unable to process order in storefront")