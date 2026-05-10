import json
import uuid
from datetime import datetime, timezone

import aio_pika
from flask import current_app


EXCHANGE_NAME = "payment.events"


async def publish_payment_succeeded_async(payment) -> None:
    if not current_app.config.get("PAYMENT_EVENTS_ENABLED", True):
        return

    connection = await aio_pika.connect_robust(
        host=current_app.config["RABBITMQ_HOST"],
        port=current_app.config["RABBITMQ_PORT"],
        login=current_app.config["RABBITMQ_USER"],
        password=current_app.config["RABBITMQ_PASSWORD"],
    )

    async with connection:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=10)

        exchange = await channel.declare_exchange(
            EXCHANGE_NAME,
            aio_pika.ExchangeType.TOPIC,
            durable=True
        )

        event = {
            "event_id": str(uuid.uuid4()),
            "event_type": "PaymentSucceeded",
            "source": "payment-service",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": {
                "payment_id": payment.id,
                "reservation_id": payment.reservation_id,
                "user_id": payment.user_id,
                "amount": float(payment.amount),
                "currency": payment.currency,
            },
        }

        message = aio_pika.Message(
            body=json.dumps(event).encode(),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json"
        )

        await exchange.publish(
            message,
            routing_key="payment.succeeded"
        )

        current_app.logger.info(
            "Published async PaymentSucceeded event_id=%s",
            event["event_id"]
        )
