import smtplib
from email.mime.text import MIMEText
from config import Config


def send_email(to_email: str, subject: str, body: str):
    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = Config.SMTP_FROM
    msg["To"] = to_email

    if Config.NOTIFICATION_DRY_RUN or not Config.SMTP_USER or not Config.SMTP_PASSWORD:
        print(
            f"[notification-service] DRY_RUN email to={to_email} subject={subject}"
        )
        return

    with smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT) as server:
        server.starttls()
        server.login(Config.SMTP_USER, Config.SMTP_PASSWORD)
        server.send_message(msg)
