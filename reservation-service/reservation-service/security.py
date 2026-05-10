import os

from jose import JWTError, jwt


SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret")
ALGORITHM = "HS512"


def decode_access_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise ValueError("Invalid token") from exc
    subject = payload.get("sub")
    role = payload.get("role")
    if not subject or not role:
        raise ValueError("Invalid token payload")
    return {"user_id": int(subject), "role": role}
