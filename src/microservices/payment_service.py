import logging
import random
import time

from fastapi import FastAPI, HTTPException
from opentelemetry import metrics, trace
from opentelemetry.trace import Status, StatusCode
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.view import (
    View,
    ExplicitBucketHistogramAggregation,
)
from opentelemetry.sdk.metrics.export import (
    PeriodicExportingMetricReader,
)
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import (
    OTLPMetricExporter,
)

logger = logging.getLogger("payment-service")
logger.setLevel(logging.INFO)

# ------------------------------------------------------
# OpenTelemetry Tracing
# ------------------------------------------------------

tracer = trace.get_tracer("payment.tracer")

# ------------------------------------------------------
# OpenTelemetry Metrics Configuration
# ------------------------------------------------------

payment_histogram_view = View(
    instrument_name="payment_processing_duration",
    aggregation=ExplicitBucketHistogramAggregation(
        boundaries=[
            0.025,
            0.05,
            0.075,
            0.1,
            0.125,
            0.15,
            0.2,
            0.3,
            0.5,
            1.0,
            2.0,
        ]
    ),
)

metric_reader = PeriodicExportingMetricReader(
    OTLPMetricExporter()
)

meter_provider = MeterProvider(
    metric_readers=[metric_reader],
    views=[payment_histogram_view],
)

metrics.set_meter_provider(meter_provider)

meter = metrics.get_meter("payment.meter")

# ------------------------------------------------------
# Metrics
# ------------------------------------------------------

payments_processed = meter.create_counter(
    "payments_processed",
    description="Total payments processed",
    unit="1"
)

payments_failed = meter.create_counter(
    "payments_failed",
    description="Total payments that failed",
    unit="1"
)

payment_amount = meter.create_counter(
    "payment_amount",
    description="Total value of payments processed",
    unit="1"
)

payment_duration = meter.create_histogram(
    "payment_processing_duration",
    description="Time spent processing payments",
    unit="s"
)

# ------------------------------------------------------
# Application
# ------------------------------------------------------

app = FastAPI(title="Payment Service")

PAYMENT_METHODS = [
    "credit_card",
    "debit_card",
    "paypal",
    "apple_pay",
]

CARD_TYPES = [
    "visa",
    "mastercard",
    "amex",
]

GATEWAYS = [
    "stripe",
    "adyen",
    "square",
]

CURRENCIES = [
    "AUD",
    "USD",
    "EUR",
]

CUSTOMER_TYPES = [
    "new",
    "returning",
]


@app.get("/payments")
def process_payment(fail: bool = False):

    # Randomly select bounded label values
    payment_method = random.choice(PAYMENT_METHODS)
    gateway = random.choice(GATEWAYS)
    currency = random.choice(CURRENCIES)
    customer_type = random.choice(CUSTOMER_TYPES)

    # Card type only applies to card payments
    if payment_method in ["credit_card", "debit_card"]:
        card_type = random.choice(CARD_TYPES)
    else:
        card_type = "none"

    amount = round(random.uniform(20.0, 500.0), 2)

    base_labels = {
        "payment_method": payment_method,
        "card_type": card_type,
        "gateway": gateway,
        "currency": currency,
        "customer_type": customer_type,
    }

    # --------------------------------------------------
    # Custom payment processing span
    # --------------------------------------------------

    with tracer.start_as_current_span(
        "payment.processing"
    ) as span:

        span.set_attribute("payment.method", payment_method)
        span.set_attribute("payment.card_type", card_type)
        span.set_attribute("payment.gateway", gateway)
        span.set_attribute("payment.currency", currency)
        span.set_attribute("payment.amount", amount)
        span.set_attribute("customer.type", customer_type)

        # Simulate processing delay
        start_time = time.perf_counter()

        time.sleep(random.uniform(0.05, 0.15))

        # Record payment outcome in the span
        if fail:
            span.set_attribute("payment.status", "declined")
            span.set_attribute(
                "payment.failure_reason",
                "insufficient_funds"
            )

            span.add_event("Payment declined")

            span.set_status(
                Status(
                    StatusCode.ERROR,
                    "Transaction declined"
                )
            )

        else:
            span.set_attribute("payment.status", "approved")

            span.add_event("Payment approved")

    # --------------------------------------------------
    # Failed payment
    # --------------------------------------------------

    if fail:
        failure_labels = {
            **base_labels,
            "status": "declined",
            "reason": "insufficient_funds",
        }

        payments_failed.add(1, failure_labels)
        payments_processed.add(1, failure_labels)

        duration = time.perf_counter() - start_time
        payment_duration.record(duration, failure_labels)

        logger.error(
            "Payment declined. method=%s card_type=%s "
            "gateway=%s amount=%.2f",
            payment_method,
            card_type,
            gateway,
            amount,
        )

        raise HTTPException(
            status_code=502,
            detail="Transaction declined"
        )

    # --------------------------------------------------
    # Successful payment
    # --------------------------------------------------

    success_labels = {
        **base_labels,
        "status": "approved",
        "reason": "none",
    }

    payments_processed.add(1, success_labels)

    payment_amount.add(
        amount,
        success_labels
    )

    duration = time.perf_counter() - start_time

    payment_duration.record(
        duration,
        success_labels
    )

    logger.info(
        "Payment successfully processed. "
        "method=%s card_type=%s gateway=%s amount=%.2f",
        payment_method,
        card_type,
        gateway,
        amount,
    )

    return {
        "transaction_id": "tx_9921",
        "amount": amount,
        "currency": currency,
        "payment_method": payment_method,
        "card_type": card_type,
        "gateway": gateway,
        "status": "APPROVED",
    }