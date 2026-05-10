import os


class Config:
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        "mysql+pymysql://payment:payment@payment-db:3306/paymentdb",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
    STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    PAYMENT_SUCCESS_URL = os.getenv(
        "PAYMENT_SUCCESS_URL",
        "http://localhost:3000/payment/success",
    )
    PAYMENT_CANCEL_URL = os.getenv(
        "PAYMENT_CANCEL_URL",
        "http://localhost:3000/payment/cancel",
    )
    RESERVATION_SERVICE_URL = os.getenv(
        "RESERVATION_SERVICE_URL",
        "http://reservation-service:8000",
    )
    INTERNAL_SYNC_TOKEN = os.getenv("INTERNAL_SYNC_TOKEN", "")
    INTERNAL_REQUEST_TIMEOUT = float(os.getenv("INTERNAL_REQUEST_TIMEOUT", "10"))
    PENDING_PAYMENT_TTL_MINUTES = int(os.getenv("PENDING_PAYMENT_TTL_MINUTES", "15"))

    RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
    RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
    RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
    RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
    PAYMENT_EVENTS_ENABLED = os.getenv("PAYMENT_EVENTS_ENABLED", "true").lower() == "true"
