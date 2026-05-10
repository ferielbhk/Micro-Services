from decimal import Decimal

import stripe
from flask import current_app

##setup api_key de stripe
def _configure_stripe() -> None:
    secret_key = current_app.config.get("STRIPE_SECRET_KEY")
    if not secret_key:
        raise RuntimeError("STRIPE_SECRET_KEY is not configured")
    stripe.api_key = secret_key

##fonction initial dans le process de paiement
def create_checkout_session(payment):
    _configure_stripe()

    ##convertir le montant en entier
    unit_amount = int((Decimal(payment.amount) * Decimal("100")).quantize(Decimal("1")))

    session = stripe.checkout.Session.create(
        mode="payment",
        ##définit ce que l’utilisateur paie
        line_items=[
            {
                "price_data": {
                    "currency": payment.currency,
                    "unit_amount": unit_amount,
                    "product_data": {
                        "name": f"Reservation #{payment.reservation_id}",
                    },
                },
                "quantity": 1,
            }
        ],
        success_url=current_app.config["PAYMENT_SUCCESS_URL"],
        cancel_url=current_app.config["PAYMENT_CANCEL_URL"],
        ##on peut récupérer dans un webhook evet['data']['object']['metadata'] tout en évitant des rq de bd complexes
        metadata={
            "payment_id": str(payment.id),
            "reservation_id": str(payment.reservation_id),
            "user_id": str(payment.user_id),
        },
    )
    ## session retournée contient checkout_url , payment_id , status , stripe_session_id
    return session

## récupérer une session stripe existante
def retrieve_checkout_session(session_id: str):
    _configure_stripe()
    return stripe.checkout.Session.retrieve(session_id)


def construct_webhook_event(payload: bytes, signature_header: str):
    _configure_stripe()
    webhook_secret = current_app.config.get("STRIPE_WEBHOOK_SECRET")
    if not webhook_secret:
        raise RuntimeError("STRIPE_WEBHOOK_SECRET is not configured")
    return stripe.Webhook.construct_event(payload, signature_header, webhook_secret)
