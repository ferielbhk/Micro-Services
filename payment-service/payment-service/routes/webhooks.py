import json
import asyncio

import stripe
from flask import Blueprint, current_app, jsonify, request

from extensions import db
from models import Payment, StripeWebhookEvent
from services.event_publisher import publish_payment_succeeded_async
from services.stripe_service import construct_webhook_event
from services.reservation_client import mark_reservation_paid

webhooks_bp = Blueprint("webhooks", __name__, url_prefix="/payments")


def _get_signature_header() -> str:
    # Some proxies/gateways may pass the signature with a different header casing.
    candidates = [
        request.headers.get("Stripe-Signature", ""),
        request.headers.get("stripe-signature", ""),
        request.headers.get("X-Stripe-Signature", ""),
    ]
    for value in candidates:
        if value:
            return value
    return ""


def _debug_log_request(prefix: str, payload: bytes, sig_header: str) -> None:
    current_app.logger.info(
        "%s content_type=%s content_length=%s has_signature=%s user_agent=%s",
        prefix,
        request.headers.get("Content-Type"),
        len(payload),
        bool(sig_header),
        request.headers.get("User-Agent"),
    )
    if current_app.config.get("WEBHOOK_DEBUG", True):
        current_app.logger.info(
            "%s headers stripe_signature=%s x_forwarded_for=%s x_forwarded_proto=%s",
            prefix,
            sig_header[:120] if sig_header else "",
            request.headers.get("X-Forwarded-For", ""),
            request.headers.get("X-Forwarded-Proto", ""),
        )


@webhooks_bp.post("/webhook")
def stripe_webhook():
    payload = request.data
    sig_header = _get_signature_header()
    _debug_log_request("[webhook] incoming", payload, sig_header)

    if not sig_header:
        current_app.logger.warning(
            "[webhook] missing Stripe-Signature header. "
            "If testing locally, run: stripe listen --forward-to localhost:8000/payments/webhook"
        )
        return (
            jsonify(
                {
                    "error": "Missing Stripe-Signature header",
                    "hint": "Use Stripe CLI forwarding: stripe listen --forward-to localhost:8000/payments/webhook",
                }
            ),
            400,
        )

    try:
        event = construct_webhook_event(payload, sig_header)
    except ValueError as exc:
        current_app.logger.warning(
            "[webhook] invalid payload error=%s body_preview=%s",
            str(exc),
            payload[:200].decode("utf-8", errors="ignore"),
        )
        return jsonify({"error": f"Invalid payload: {str(exc)}"}), 400
    except stripe.error.SignatureVerificationError as exc:
        body_preview = payload[:200].decode("utf-8", errors="ignore")
        current_app.logger.warning(
            "[webhook] invalid signature error=%s signature_preview=%s body_preview=%s",
            str(exc),
            sig_header[:120],
            body_preview,
        )

        event_id = None
        try:
            event_id = json.loads(payload.decode("utf-8")).get("id")
        except Exception:
            pass
        return (
            jsonify(
                {
                    "error": f"Invalid signature: {str(exc)}",
                    "event_id_hint": event_id,
                    "has_signature_header": bool(sig_header),
                }
            ),
            400,
        )
    except Exception as exc:  # noqa: BLE001
        current_app.logger.exception("[webhook] setup error: %s", exc)
        return jsonify({"error": f"Webhook setup error: {str(exc)}"}), 500

    event_id = event.get("id")
    event_type = event.get("type")
    current_app.logger.info("[webhook] verified event_id=%s type=%s", event_id, event_type)

    if not event_id or not event_type:
        return jsonify({"error": "Malformed Stripe event"}), 400

    if StripeWebhookEvent.query.filter_by(stripe_event_id=event_id).first():
        current_app.logger.info("[webhook] duplicate event ignored event_id=%s", event_id)
        return jsonify({"status": "already_processed"}), 200

    data_object = event.get("data", {}).get("object", {})
    payment_for_event = None

    if event_type == "checkout.session.completed":
        session_id = data_object.get("id")
        payment_intent = data_object.get("payment_intent")
        payment_for_event = Payment.query.filter_by(stripe_session_id=session_id).first()
        if payment_for_event is not None:
            payment_for_event.status = "paid"
            if payment_intent:
                payment_for_event.stripe_payment_intent_id = payment_intent

    elif event_type == "payment_intent.payment_failed":
        payment_intent = data_object.get("id")
        payment_for_event = Payment.query.filter_by(stripe_payment_intent_id=payment_intent).first()
        if payment_for_event is not None:
            payment_for_event.status = "failed"

    elif event_type == "charge.refunded":
        payment_intent = data_object.get("payment_intent")
        payment_for_event = Payment.query.filter_by(stripe_payment_intent_id=payment_intent).first()
        if payment_for_event is not None:
            payment_for_event.status = "refunded"

    if event_type == "checkout.session.completed" and payment_for_event is not None:
        try:
            mark_reservation_paid(
                reservation_id=payment_for_event.reservation_id,
                user_id=payment_for_event.user_id,
                payment_id=payment_for_event.id,
            )
            asyncio.run(publish_payment_succeeded_async(payment_for_event))
        except Exception as exc:  # noqa: BLE001
            db.session.rollback()
            current_app.logger.warning(
                "Payment sync/publish failed for payment_id=%s: %s",
                payment_for_event.id,
                exc,
            )
            # Non-2xx => Stripe retries webhook, helping eventual consistency.
            return jsonify({"error": "Webhook processing failed, retry later"}), 503

    webhook_event = StripeWebhookEvent(
        stripe_event_id=event_id,
        event_type=event_type,
    )
    db.session.add(webhook_event)
    try:
        db.session.commit()
    except Exception as exc:  # noqa: BLE001
        db.session.rollback()
        current_app.logger.exception("[webhook] commit failed for event_id=%s: %s", event_id, exc)
        return jsonify({"error": f"Database commit failed: {str(exc)}"}), 500

    current_app.logger.info("[webhook] processed event_id=%s type=%s", event_id, event_type)
    return jsonify({"status": "ok"}), 200
