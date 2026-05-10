from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

import stripe
from flask import Blueprint, current_app, jsonify, request

from extensions import db
from models import Payment
from security import decode_access_token
from services.reservation_client import get_reservation
from services.stripe_service import create_checkout_session, retrieve_checkout_session


payments_bp = Blueprint("payments", __name__, url_prefix="/payments")


def _get_authenticated_user() -> dict:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise ValueError("Missing Bearer token")

    token = auth_header.split(" ", 1)[1].strip()
    if not token:
        raise ValueError("Missing Bearer token")

    return decode_access_token(token)


def _resolve_existing_payment(existing_payment: Payment) -> tuple[str, dict]:
    if existing_payment.status == "paid":
        return "paid", {
            "error": "Payment already completed for this reservation",
            "existing_payment_id": existing_payment.id,
            "existing_status": existing_payment.status,
        }

    # Keep pending payment reusable if Stripe session is still open.
    if existing_payment.status == "pending":
        if existing_payment.stripe_session_id:
            try:
                session = retrieve_checkout_session(existing_payment.stripe_session_id)
                session_status = getattr(session, "status", None)  # open | complete | expired
                payment_status = getattr(session, "payment_status", None)  # paid | unpaid | no_payment_required
                if payment_status == "paid":
                    existing_payment.status = "paid"
                    if getattr(session, "payment_intent", None):
                        existing_payment.stripe_payment_intent_id = session.payment_intent
                    db.session.commit()
                    return "paid", {
                        "error": "Payment already completed for this reservation",
                        "existing_payment_id": existing_payment.id,
                        "existing_status": existing_payment.status,
                    }
                if session_status == "open" and getattr(session, "url", None):
                    return "reuse", {
                        "message": "Existing pending payment reused",
                        "payment_id": existing_payment.id,
                        "status": existing_payment.status,
                        "checkout_url": session.url,
                        "stripe_session_id": existing_payment.stripe_session_id,
                    }
                # Stripe session cannot continue (expired/complete unpaid): release lock.
                existing_payment.status = "failed"
                db.session.commit()
                return "released", {}
            except stripe.error.StripeError as exc:
                current_app.logger.warning(
                    "[payments] failed to inspect Stripe session id=%s err=%s",
                    existing_payment.stripe_session_id,
                    exc,
                )

        ttl_minutes = int(current_app.config.get("PENDING_PAYMENT_TTL_MINUTES", 15))
        safe_point = datetime.utcnow() - timedelta(minutes=ttl_minutes)
        marker = existing_payment.updated_at or existing_payment.created_at
        if marker and marker > safe_point:
            return "pending", {
                "error": "A payment is still pending for this reservation",
                "existing_payment_id": existing_payment.id,
                "existing_status": existing_payment.status,
            }

        existing_payment.status = "failed"
        db.session.commit()
        return "released", {}

    return "other", {
        "error": "A payment already exists for this reservation",
        "existing_payment_id": existing_payment.id,
        "existing_status": existing_payment.status,
    }


@payments_bp.post("/create-checkout-session")
def create_payment_checkout_session():
    try:
        current_user = _get_authenticated_user()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 401

    payload = request.get_json(silent=True) or {}

    required_fields = ("reservation_id", "amount", "currency")
    missing = [field for field in required_fields if field not in payload]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    try:
        reservation_id = int(payload["reservation_id"])
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid reservation_id"}), 400

    try:
        amount = Decimal(str(payload["amount"]))
    except (InvalidOperation, TypeError):
        return jsonify({"error": "Invalid amount"}), 400

    if amount <= 0:
        return jsonify({"error": "Amount must be greater than 0"}), 400

    try:
        reservation = get_reservation(reservation_id)
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503

    if reservation is None:
        return jsonify({"error": "Reservation not found"}), 404

    reservation_user_id = int(reservation.get("user_id", 0))
    token_user_id = int(current_user["user_id"])
    if reservation_user_id != token_user_id:
        return jsonify({"error": "Reservation does not belong to authenticated user"}), 403

    if "user_id" in payload:
        try:
            request_user_id = int(payload["user_id"])
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid user_id"}), 400
        if request_user_id != token_user_id:
            return jsonify({"error": "user_id mismatch with authenticated user"}), 403

    if reservation.get("status") == "paid":
        return jsonify({"error": "Reservation already paid"}), 409

    existing_payment = (
        Payment.query.filter(
            Payment.reservation_id == reservation_id,
            Payment.user_id == token_user_id,
            Payment.status.in_(("pending", "paid")),
        )
        .order_by(Payment.id.desc())
        .first()
    )
    if existing_payment is not None:
        action, payload_out = _resolve_existing_payment(existing_payment)
        if action == "reuse":
            return jsonify(payload_out), 200
        if action in ("paid", "pending", "other"):
            return jsonify(payload_out), 409

    payment = Payment(
        reservation_id=reservation_id,
        user_id=token_user_id,
        amount=amount.quantize(Decimal("0.01")),
        currency=str(payload["currency"]).lower(),
        status="pending",
    )

    db.session.add(payment)
    db.session.commit()

    try:
        session = create_checkout_session(payment)
        payment.stripe_session_id = session.id
        if getattr(session, "payment_intent", None):
            payment.stripe_payment_intent_id = session.payment_intent
        db.session.commit()
    except stripe.error.StripeError as exc:
        payment.status = "failed"
        db.session.commit()
        return jsonify({"error": f"Stripe error: {str(exc)}"}), 502
    except Exception as exc:  # noqa: BLE001
        payment.status = "failed"
        db.session.commit()
        return jsonify({"error": f"Unexpected error: {str(exc)}"}), 500

    return (
        jsonify(
            {
                "payment_id": payment.id,
                "status": payment.status,
                "checkout_url": session.url,
                "stripe_session_id": payment.stripe_session_id,
            }
        ),
        201,
    )


@payments_bp.get("/<int:payment_id>")
def get_payment(payment_id: int):
    try:
        current_user = _get_authenticated_user()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 401

    payment = Payment.query.get(payment_id)
    if payment is None:
        return jsonify({"error": "Payment not found"}), 404
    if current_user["role"] != "admin" and payment.user_id != int(current_user["user_id"]):
        return jsonify({"error": "Not authorized"}), 403
    return jsonify(payment.to_dict()), 200
