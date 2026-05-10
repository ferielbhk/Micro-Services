from sqlalchemy.orm import Session

import models
import schemas


def get_reservation(db: Session, reservation_id: int):
    return db.query(models.Reservation).filter(models.Reservation.id == reservation_id).first()


def get_reservations(db: Session, skip: int = 0, limit: int = 100):
    return db.query(models.Reservation).offset(skip).limit(limit).all()


def get_user_snapshot(db: Session, user_id: int):
    return db.query(models.UserSnapshot).filter(models.UserSnapshot.id == user_id).first()


def list_user_snapshots(db: Session, skip: int = 0, limit: int = 100):
    return db.query(models.UserSnapshot).offset(skip).limit(limit).all()

#Idempotence ✅ : Réception de plusieurs events identiques → pas de doublons, toujours la dernière version des données
#Cohérence des données ✅
def upsert_user_snapshot(db: Session, user_id: int, email: str, name: str, role: str):
    snapshot = get_user_snapshot(db, user_id)
    if snapshot is None:
        snapshot = models.UserSnapshot(id=user_id, email=email, name=name, role=role)
        db.add(snapshot)
    else:
        snapshot.email = email
        snapshot.name = name
        snapshot.role = role
    db.commit()
    db.refresh(snapshot)
    return snapshot


def delete_user_snapshot(db: Session, user_id: int):
    snapshot = get_user_snapshot(db, user_id)
    if snapshot is None:
        return None
    db.delete(snapshot)
    db.commit()
    return snapshot


def has_overlap(db: Session, room_id: int, start_date, end_date, exclude_id: int | None = None) -> bool:
    query = db.query(models.Reservation).filter(
        models.Reservation.room_id == room_id,
        models.Reservation.start_date < end_date,
        models.Reservation.end_date > start_date,
    )
    if exclude_id is not None:
        query = query.filter(models.Reservation.id != exclude_id)
    return query.first() is not None


def create_reservation(db: Session, reservation: schemas.ReservationCreate):
    db_reservation = models.Reservation(
        user_id=reservation.user_id,
        room_id=reservation.room_id,
        start_date=reservation.start_date,
        end_date=reservation.end_date,
        status=reservation.status,
        description=reservation.description,
    )
    db.add(db_reservation)
    db.commit()
    db.refresh(db_reservation)
    return db_reservation


def update_reservation(db: Session, reservation_id: int, reservation: schemas.ReservationUpdate):
    db_reservation = get_reservation(db, reservation_id)
    if not db_reservation:
        return None
    if reservation.user_id is not None:
        db_reservation.user_id = reservation.user_id
    if reservation.room_id is not None:
        db_reservation.room_id = reservation.room_id
    if reservation.start_date is not None:
        db_reservation.start_date = reservation.start_date
    if reservation.end_date is not None:
        db_reservation.end_date = reservation.end_date
    if reservation.status is not None:
        db_reservation.status = reservation.status
    if reservation.description is not None:
        db_reservation.description = reservation.description
    db.commit()
    db.refresh(db_reservation)
    return db_reservation


def delete_reservation(db: Session, reservation_id: int):
    db_reservation = get_reservation(db, reservation_id)
    if not db_reservation:
        return None
    db.delete(db_reservation)
    db.commit()
    return db_reservation


def mark_reservation_paid(db: Session, reservation_id: int, user_id: int):
    reservation = get_reservation(db, reservation_id)
    if reservation is None:
        return None, "not_found"
    if reservation.user_id != user_id:
        return None, "user_mismatch"
    if reservation.status != "paid":
        reservation.status = "paid"
        db.commit()
        db.refresh(reservation)
    return reservation, "ok"
