import os


def _to_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
    RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
    RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
    RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")

    SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("SMTP_FROM", "no-reply@foyer.local")
    NOTIFICATION_DRY_RUN = _to_bool(os.getenv("NOTIFICATION_DRY_RUN", "true"), True)
    INTERNAL_SYNC_TOKEN = os.getenv("INTERNAL_SYNC_TOKEN", "")
    USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://user-service:8000")
    INTERNAL_REQUEST_TIMEOUT = float(os.getenv("INTERNAL_REQUEST_TIMEOUT", "10"))
