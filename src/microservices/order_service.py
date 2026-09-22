import logging
import random
import requests
from fastapi import FastAPI, HTTPException
from opentelemetry import metrics

logger = logging.getLogger("order-service")
logger.setLevel(logging.INFO)

meter = metrics.get_meter("order.meter")

orders_created = meter.create_counter(
    "orders_created_total",
    description="Total orders created",
    unit="1"
)

app = FastAPI(title="Order Service")

PAYMENT_SERVICE_URL = "http://payment-service:8002/payments"

# Bounded label values suitable for Prometheus/PromQL
PRODUCTS = [
    {
        "type": "laptop",
        "category": "electronics",
        "tier": "premium",
    },
    {
        "type": "phone",
        "category": "electronics",
        "tier": "standard",
    },
    {
        "type": "headphones",
        "category": "electronics",
        "tier": "budget",
    },
    {
        "type": "coffee_machine",
        "category": "appliances",
        "tier": "premium",
    },
    {
        "type": "backpack",
        "category": "accessories",
        "tier": "standard",
    },
]

PAYMENT_METHODS = [
    "credit_card",
    "paypal",
    "apple_pay",
]

CUSTOMER_TYPES = [
    "new",
    "returning",
]

@app.get("/orders")
def create_order(fail: bool = False):
    product = random.choice(PRODUCTS)
    payment_method = random.choice(PAYMENT_METHODS)
    customer_type = random.choice(CUSTOMER_TYPES)

    labels = {
        "status": "processing",
        "product_type": product["type"],
        "product_category": product["category"],
        "product_tier": product["tier"],
        "payment_method": payment_method,
        "customer_type": customer_type,
    }

    orders_created.add(1, labels)

    logger.info(
        "Order Service created pending order. "
        "product=%s category=%s tier=%s payment_method=%s customer_type=%s",
        product["type"],
        product["category"],
        product["tier"],
        payment_method,
        customer_type,
    )

    try:
        response = requests.get(
            PAYMENT_SERVICE_URL,
            params={"fail": fail},
            timeout=3
        )
        response.raise_for_status()

        return {
            "order_id": "ord_88102",
            "status": "CONFIRMED",
            "product": product,
            "payment_method": payment_method,
            "customer_type": customer_type,
            "payment": response.json(),
        }

    except Exception as exc:
        logger.error(
            "Order Service failed during payment step: %s",
            str(exc)
        )

        raise HTTPException(
            status_code=500,
            detail="Payment processing failed"
        )