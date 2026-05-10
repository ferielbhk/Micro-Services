from sqlalchemy.orm import Session

import models
import schemas
from security import get_password_hash

#Sans .first() : la query n'est pas encore exécutée
def get_user(db: Session, user_id: int):
    return db.query(models.User).filter(models.User.id == user_id).first()


def get_user_by_email(db: Session, email: str):
    return db.query(models.User).filter(models.User.email == email).first()


def get_users(db: Session, skip: int = 0, limit: int = 100):
    return db.query(models.User).offset(skip).limit(limit).all()


def create_user(db: Session, user: schemas.UserCreate, commit: bool = True):
    db_user = models.User(
        email=user.email,
        name=user.name,
        phone=user.phone,
        password_hash=get_password_hash(user.password),
        role=user.role,
    )
    db.add(db_user)
    db.flush()
    if commit:
        db.commit()
    db.refresh(db_user)
    return db_user


def update_user(db: Session, user_id: int, user: schemas.UserUpdate, commit: bool = True):
    db_user = get_user(db, user_id)
    if not db_user:
        return None
    if user.email is not None:
        db_user.email = user.email
    if user.name is not None:
        db_user.name = user.name
    if user.phone is not None:
        db_user.phone = user.phone
    if user.role is not None:
        db_user.role = user.role
    if commit:
        db.commit()
        db.refresh(db_user)
    return db_user


def delete_user(db: Session, user_id: int, commit: bool = True):
    db_user = get_user(db, user_id)
    if not db_user:
        return None
    db.delete(db_user)
    if commit:
        db.commit()
    return db_user
