import asyncio
import json

import aio_pika
import httpx

from config import Config
from email_service import send_email


EXCHANGE_NAME = "payment.events"
QUEUE_NAME = "notification.payment.succeeded"


async def fetch_user_email(user_id: int) -> str | None:
    headers = {}
    if Config.INTERNAL_SYNC_TOKEN:
        headers["X-Internal-Token"] = Config.INTERNAL_SYNC_TOKEN

    url = f"{Config.USER_SERVICE_URL.rstrip('/')}/internal/users-snapshot"
    try:
        async with httpx.AsyncClient(timeout=Config.INTERNAL_REQUEST_TIMEOUT) as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            users = response.json()
    except Exception as exc:  # noqa: BLE001
        print(f"[notification-service] unable to fetch users snapshot: {exc}")
        return None

    for user in users:
        if int(user.get("id", -1)) == user_id:
            return user.get("email")
    return None


async def process_message(message: aio_pika.IncomingMessage):
    async with message.process(requeue=False):
        try:
            event = json.loads(message.body.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"[notification-service] invalid JSON payload: {exc}")
            return

        event_type = event.get("event_type") or event.get("type")
        if event_type not in ("PaymentSucceeded", "PAYMENT_SUCCESS"):
            return

        data = event.get("data", {}) or {}
        user_id = data.get("user_id")
        amount = data.get("amount")
        currency = data.get("currency", "eur")
        reservation_id = data.get("reservation_id")
        payment_id = data.get("payment_id")

        if user_id is None:
            print(f"[notification-service] missing user_id in event: {event}")
            return

        email = data.get("email")
        if not email:
            email = await fetch_user_email(int(user_id))

        if not email:
            print(
                f"[notification-service] no email found for user_id={user_id} "
                f"(payment_id={payment_id})"
            )
            return

        subject = "Payment Confirmation"
        body = (
            "Payment Successful\n\n"
            f"Reservation ID: {reservation_id}\n"
            f"Payment ID: {payment_id}\n"
            f"Amount: {amount} {str(currency).upper()}\n\n"
            "Thank you for your purchase."
        )

        try:
            send_email(to_email=email, subject=subject, body=body)
            print(f"[notification-service] email sent to {email}")
        except Exception as exc:  # noqa: BLE001
            print(f"[notification-service] email sending failed: {exc}")


async def start_consumer():
    connection = await aio_pika.connect_robust(
        host=Config.RABBITMQ_HOST,
        port=Config.RABBITMQ_PORT,
        login=Config.RABBITMQ_USER,
        password=Config.RABBITMQ_PASSWORD,
    )

    channel = await connection.channel()
    await channel.set_qos(prefetch_count=10)

    exchange = await channel.declare_exchange(
        EXCHANGE_NAME,
        aio_pika.ExchangeType.TOPIC,
        durable=True,
    )

    queue = await channel.declare_queue(QUEUE_NAME, durable=True)
    await queue.bind(exchange, routing_key="payment.succeeded")
    await queue.consume(process_message)

    print("[notification-service] waiting for payment events...")
    await asyncio.Future()
