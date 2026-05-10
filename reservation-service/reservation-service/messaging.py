import json
import os

import aio_pika
from aio_pika import ExchangeType

import crud
from database import SessionLocal


RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")

RABBITMQ_URL = f"amqp://{RABBITMQ_USER}:{RABBITMQ_PASSWORD}@{RABBITMQ_HOST}:{RABBITMQ_PORT}/"
USER_EXCHANGE_NAME = "user.events"
USER_QUEUE_NAME = "reservation.user.events"
PAYMENT_EXCHANGE_NAME = "payment.events"
PAYMENT_QUEUE_NAME = "reservation.payment.events"


async def start_consumer(app) -> None:
    connection = await aio_pika.connect_robust(RABBITMQ_URL)
    channel = await connection.channel()
    user_exchange = await channel.declare_exchange(USER_EXCHANGE_NAME, ExchangeType.TOPIC, durable=True)
    user_queue = await channel.declare_queue(USER_QUEUE_NAME, durable=True)
    #tous les events qui commencent par user.
    await user_queue.bind(user_exchange, routing_key="user.*")
    payment_exchange = await channel.declare_exchange(
        PAYMENT_EXCHANGE_NAME,
        ExchangeType.TOPIC,
        durable=True,
    )
    payment_queue = await channel.declare_queue(PAYMENT_QUEUE_NAME, durable=True)
    await payment_queue.bind(payment_exchange, routing_key="payment.succeeded")

    async def handle_user_message(message: aio_pika.IncomingMessage) -> None:
        async with message.process():
            payload = json.loads(message.body.decode("utf-8"))
            event_type = payload.get("event_type")
            data = payload.get("data") or {}
            user_id = data.get("user_id")
            if not user_id:
                return
            db = SessionLocal()
            try:
                if event_type in ("UserCreated", "UserUpdated"):
                    crud.upsert_user_snapshot(
                        db,
                        int(user_id),
                        data.get("email", ""),
                        data.get("name", ""),
                        data.get("role", "user"),
                    )
                elif event_type == "UserDeleted":
                    crud.delete_user_snapshot(db, int(user_id))
            finally:
                db.close()
            print(f"[reservation-service] received user event: {payload}")

    async def handle_payment_message(message: aio_pika.IncomingMessage) -> None:
        async with message.process():
            payload = json.loads(message.body.decode("utf-8"))
            event_type = payload.get("event_type")
            if event_type != "PaymentSucceeded":
                return
            data = payload.get("data") or {}
            reservation_id = data.get("reservation_id")
            user_id = data.get("user_id")
            if not reservation_id or not user_id:
                return

            db = SessionLocal()
            try:
                _, result = crud.mark_reservation_paid(db, int(reservation_id), int(user_id))
            finally:
                db.close()

            print(
                "[reservation-service] received payment event: "
                f"event_type={event_type} reservation_id={reservation_id} user_id={user_id} result={result}"
            )

    await user_queue.consume(handle_user_message)
    await payment_queue.consume(handle_payment_message)

    app.state.rabbit_connection = connection
    app.state.rabbit_channel = channel
    app.state.rabbit_user_queue = user_queue
    app.state.rabbit_payment_queue = payment_queue


async def stop_consumer(app) -> None:
    connection = getattr(app.state, "rabbit_connection", None)
    if connection:
        await connection.close()
