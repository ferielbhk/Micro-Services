import os
from typing import List

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

import crud
import models
import schemas
from database import SessionLocal, engine
from messaging import start_consumer, stop_consumer
from security import decode_access_token

app = FastAPI(title="Reservation Service")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/signin")
INTERNAL_SYNC_TOKEN = os.getenv("INTERNAL_SYNC_TOKEN")
USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://user-service:8000")


async def sync_users_snapshot() -> None:
    headers = {}
    if INTERNAL_SYNC_TOKEN:
        headers["X-Internal-Token"] = INTERNAL_SYNC_TOKEN
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(f"{USER_SERVICE_URL}/internal/users-snapshot", headers=headers)
        resp.raise_for_status()
        users = resp.json()
    db = SessionLocal()
    try:
        for user in users:
            crud.upsert_user_snapshot(
                db,
                int(user.get("id")),
                user.get("email", ""),
                user.get("name", ""),
                user.get("role", "user"),
            )
    finally:
        db.close()


@app.on_event("startup")
async def on_startup() -> None:
    models.Base.metadata.create_all(bind=engine)
    try:
        await sync_users_snapshot()
    except Exception:
        pass
    await start_consumer(app)


@app.on_event("shutdown")
async def on_shutdown() -> None:
    await stop_consumer(app)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(token: str = Depends(oauth2_scheme)):
    try:
        return decode_access_token(token)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def require_admin(current=Depends(get_current_user)):
    if current["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")
    return current


@app.get("/")
def root():
    return {"service": "reservation-service", "status": "ok"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/internal/reservations/{reservation_id}", response_model=schemas.ReservationRead)
def internal_read_reservation(
    reservation_id: int,
    db: Session = Depends(get_db),
    x_internal_token: str | None = Header(default=None),
):
    if INTERNAL_SYNC_TOKEN and x_internal_token != INTERNAL_SYNC_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden")
    reservation = crud.get_reservation(db, reservation_id)
    if not reservation:
        raise HTTPException(status_code=404, detail="Reservation not found")
    return reservation


@app.patch("/internal/reservations/{reservation_id}/mark-paid", response_model=schemas.ReservationRead)
def internal_mark_reservation_paid(
    reservation_id: int,
    payload: schemas.InternalMarkPaidRequest,
    db: Session = Depends(get_db),
    x_internal_token: str | None = Header(default=None),
):
    if INTERNAL_SYNC_TOKEN and x_internal_token != INTERNAL_SYNC_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden")

    reservation, result = crud.mark_reservation_paid(db, reservation_id, payload.user_id)
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Reservation not found")
    if result == "user_mismatch":
        raise HTTPException(status_code=409, detail="Reservation user mismatch")
    return reservation


@app.post("/reservations", response_model=schemas.ReservationRead, status_code=status.HTTP_201_CREATED)
def create_reservation(
    reservation: schemas.ReservationCreate,
    db: Session = Depends(get_db),
    current=Depends(get_current_user),
):
    if not crud.get_user_snapshot(db, reservation.user_id):
        raise HTTPException(status_code=404, detail="User not found")
    if crud.has_overlap(db, reservation.room_id, reservation.start_date, reservation.end_date):
        raise HTTPException(
            status_code=409,
            detail="Room already reserved for the selected dates",
        )
    return crud.create_reservation(db, reservation)


@app.get("/reservations/{reservation_id}", response_model=schemas.ReservationRead)
def read_reservation(
    reservation_id: int, db: Session = Depends(get_db), current=Depends(get_current_user)
):
    reservation = crud.get_reservation(db, reservation_id)
    if not reservation:
        raise HTTPException(status_code=404, detail="Reservation not found")
    return reservation


@app.get("/reservations", response_model=List[schemas.ReservationRead])
def read_reservations(
    skip: int = 0, limit: int = 100, db: Session = Depends(get_db), current=Depends(get_current_user)
):
    return crud.get_reservations(db, skip=skip, limit=limit)


@app.get("/users-snapshot", response_model=List[schemas.UserSnapshotRead])
def read_users_snapshot(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current=Depends(require_admin),
):
    return crud.list_user_snapshots(db, skip=skip, limit=limit)


@app.put("/reservations/{reservation_id}", response_model=schemas.ReservationRead)
def update_reservation(
    reservation_id: int,
    reservation: schemas.ReservationUpdate,
    db: Session = Depends(get_db),
    current=Depends(require_admin),
):
    existing = crud.get_reservation(db, reservation_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if reservation.user_id is not None and not crud.get_user_snapshot(db, reservation.user_id):
        raise HTTPException(status_code=404, detail="User not found")
    if (
        reservation.room_id is not None
        or reservation.start_date is not None
        or reservation.end_date is not None
    ):
        new_room_id = reservation.room_id or existing.room_id
        new_start = reservation.start_date or existing.start_date
        new_end = reservation.end_date or existing.end_date
        if new_end <= new_start:
            raise HTTPException(status_code=422, detail="end_date must be after start_date")
        if crud.has_overlap(db, new_room_id, new_start, new_end, exclude_id=reservation_id):
            raise HTTPException(
                status_code=409,
                detail="Room already reserved for the selected dates",
            )

    updated = crud.update_reservation(db, reservation_id, reservation)
    return updated


@app.delete("/reservations/{reservation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reservation(
    reservation_id: int,
    db: Session = Depends(get_db),
    current=Depends(require_admin),
):
    deleted = crud.delete_reservation(db, reservation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Reservation not found")
    return None
