import os
from typing import List

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

import crud
import models
import schemas
from database import SessionLocal, engine
from messaging import close_rabbit, connect_rabbit, publish_user_event
from security import (                                                   
    create_access_token,
    decode_access_token,
    validate_password_length,
    verify_password,
)

 #OAuth2PasswordBearer = un extracteur de token depuis les requêtes HTTP.                                                                                      
app = FastAPI(title="User Service")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/signin")
INTERNAL_SYNC_TOKEN = os.getenv("INTERNAL_SYNC_TOKEN")

#Exécute cette fonction UNE SEULE FOIS au démarrage du serveur
# Regarde tous les modèles qui héritent de Base (User)
# Pour chaque modèle → crée table ds bd
@app.on_event("startup")
async def on_startup() -> None:
    models.Base.metadata.create_all(bind=engine)
    await connect_rabbit(app)


@app.on_event("shutdown")
async def on_shutdown() -> None:
    await close_rabbit(app)
    pass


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


async def publish_or_rollback(db: Session, event_type: str, user) -> None:
    try:
        await publish_user_event(app, event_type, user)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Event publication failed; operation rolled back",
        ) from exc


@app.get("/")
def root():
    return {"service": "user-service", "status": "ok"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post(
    "/users",
    response_model=schemas.UserRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
async def create_user(user: schemas.UserCreate, db: Session = Depends(get_db)):
    existing = crud.get_user_by_email(db, user.email)
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    try:
        created = crud.create_user(db, user, commit=False)
        await publish_or_rollback(db, "UserCreated", created)
        db.commit()
        db.refresh(created)
        return created
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/users/{user_id}", response_model=schemas.UserRead)
def read_user(user_id: int, db: Session = Depends(get_db), current=Depends(get_current_user)):
    if current["role"] != "admin" and current["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="Not authorized")
    user = crud.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@app.get(
    "/users",
    response_model=List[schemas.UserRead],
    dependencies=[Depends(require_admin)],
)
def read_users(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return crud.get_users(db, skip=skip, limit=limit)


@app.get("/internal/users-snapshot", response_model=List[schemas.UserRead])
def export_users_snapshot(
    db: Session = Depends(get_db),
    x_internal_token: str | None = Header(default=None),
):
    if INTERNAL_SYNC_TOKEN and x_internal_token != INTERNAL_SYNC_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden")
    return crud.get_users(db, skip=0, limit=10000)


@app.put("/users/{user_id}", response_model=schemas.UserRead)
async def update_user(
    user_id: int,
    user: schemas.UserUpdate,
    db: Session = Depends(get_db),
    current=Depends(get_current_user),
):
    if current["role"] != "admin" and current["user_id"] != user_id:
        raise HTTPException(status_code=403, detail="Not authorized")
    if current["role"] != "admin" and user.role is not None:
        raise HTTPException(status_code=403, detail="Only admin can update role")
    updated = crud.update_user(db, user_id, user, commit=False)
    if not updated:
        raise HTTPException(status_code=404, detail="User not found")
    await publish_or_rollback(db, "UserUpdated", updated)
    db.commit()
    db.refresh(updated)
    return updated


@app.delete(
    "/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin)],
)
async def delete_user(user_id: int, db: Session = Depends(get_db)):
    deleted = crud.delete_user(db, user_id, commit=False)
    if not deleted:
        raise HTTPException(status_code=404, detail="User not found")
    await publish_or_rollback(db, "UserDeleted", deleted)
    db.commit()
    return None


@app.post("/auth/signup", response_model=schemas.UserRead, status_code=status.HTTP_201_CREATED)
async def signup(user: schemas.UserSignup, db: Session = Depends(get_db)):
    existing = crud.get_user_by_email(db, user.email)
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    try:
        user_to_create = schemas.UserCreate(
            email=user.email,
            name=user.name,
            phone=user.phone,
            password=user.password,
            role="user",
        )
        created = crud.create_user(db, user_to_create, commit=False)
        await publish_or_rollback(db, "UserCreated", created)
        db.commit()
        db.refresh(created)
        return created
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/auth/signin", response_model=schemas.Token)
def signin(payload: schemas.UserLogin, db: Session = Depends(get_db)):
    try:
        validate_password_length(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    user = crud.get_user_by_email(db, payload.email)
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_access_token(subject=str(user.id), role=user.role)
    return schemas.Token(access_token=token)
