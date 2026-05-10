import httpx
from flask import current_app


def get_reservation(reservation_id: int) -> dict | None:
    base_url = current_app.config["RESERVATION_SERVICE_URL"].rstrip("/")
    timeout = current_app.config["INTERNAL_REQUEST_TIMEOUT"]
    headers = {}

    internal_token = current_app.config.get("INTERNAL_SYNC_TOKEN")
    if internal_token:
        headers["X-Internal-Token"] = internal_token

    try:
        resp = httpx.get(
            f"{base_url}/internal/reservations/{reservation_id}",
            headers=headers,
            timeout=timeout,
        )
    except httpx.RequestError as exc:
        raise RuntimeError(f"Reservation service unreachable: {exc}") from exc

    if resp.status_code == 404:
        return None
    if resp.status_code != 200:
        raise RuntimeError(
            f"Reservation service returned {resp.status_code}: {resp.text}"
        )
    return resp.json()


def mark_reservation_paid(reservation_id: int, user_id: int, payment_id: int) -> None:
    base_url = current_app.config["RESERVATION_SERVICE_URL"].rstrip("/")
    timeout = current_app.config["INTERNAL_REQUEST_TIMEOUT"]
    headers = {"Content-Type": "application/json"}

    internal_token = current_app.config.get("INTERNAL_SYNC_TOKEN")
    if internal_token:
        headers["X-Internal-Token"] = internal_token

    payload = {
        "user_id": user_id,
        "payment_id": payment_id,
    }

    try:
        resp = httpx.patch(
            f"{base_url}/internal/reservations/{reservation_id}/mark-paid",
            headers=headers,
            json=payload,
            timeout=timeout,
        )
    except httpx.RequestError as exc:
        raise RuntimeError(f"Reservation service unreachable: {exc}") from exc

    if resp.status_code == 404:
        raise RuntimeError("Reservation not found during payment sync")
    if resp.status_code == 409:
        raise RuntimeError(f"Reservation sync conflict: {resp.text}")
    if resp.status_code != 200:
        raise RuntimeError(
            f"Reservation payment sync failed with {resp.status_code}: {resp.text}"
        )
