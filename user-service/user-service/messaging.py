import asyncio
import json
import os
import uuid
from datetime import datetime, timezone

import aio_pika
from aio_pika import ExchangeType, Message


RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")

RABBITMQ_URL = f"amqp://{RABBITMQ_USER}:{RABBITMQ_PASSWORD}@{RABBITMQ_HOST}:{RABBITMQ_PORT}/"
EXCHANGE_NAME = "user.events"


async def connect_rabbit(app) -> None:
    connection = await aio_pika.connect_robust(RABBITMQ_URL)
    channel = await connection.channel()
    exchange = await channel.declare_exchange(EXCHANGE_NAME, ExchangeType.TOPIC, durable=True)

    app.state.rabbit_connection = connection
    app.state.rabbit_channel = channel
    app.state.rabbit_exchange = exchange


async def close_rabbit(app) -> None:
    connection = getattr(app.state, "rabbit_connection", None)
    if connection:
        await connection.close()


def _routing_key(event_type: str) -> str:
    mapping = {
        "UserCreated": "user.created",
        "UserUpdated": "user.updated",
        "UserDeleted": "user.deleted",
    }
    return mapping.get(event_type, "user.unknown")


async def publish_user_event(app, event_type: str, user) -> None:
    exchange = getattr(app.state, "rabbit_exchange", None)
    if exchange is None:
        raise RuntimeError("RabbitMQ exchange is not initialized")

    event = {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "user-service",
        "data": {
            "user_id": user.id,
            "email": user.email,
            "name": user.name,
            "role": user.role,
        },
    }

    message = Message(
        body=json.dumps(event).encode("utf-8"),
        content_type="application/json",
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
    )
    last_exc = None
    for attempt in range(3):
        try:
            await exchange.publish(message, routing_key=_routing_key(event_type))
            return
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < 2:
                await asyncio.sleep(0.3 * (attempt + 1))
    raise RuntimeError("Failed to publish user event to RabbitMQ") from last_exc
