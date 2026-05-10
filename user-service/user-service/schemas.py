from typing import Literal, Optional

from pydantic import BaseModel, Field

#Literal pour les valeurs fixes
class UserBase(BaseModel):
    email: str
    name: str
    phone: Optional[str] = None
    role: Literal["user", "admin"] = "user"

#herite de UserBase et ajoute password
class UserCreate(UserBase):
    password: str = Field(..., min_length=8, max_length=12)

#utilise BaseModel dnc definit tt les choses
class UserSignup(BaseModel):
    email: str
    name: str
    phone: Optional[str] = None
    password: str = Field(..., min_length=8, max_length=12)


class UserUpdate(BaseModel):
    email: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[Literal["user", "admin"]] = None


class UserRead(UserBase):
    id: int

    class Config:
        orm_mode = True


class UserLogin(BaseModel):
    email: str
    password: str = Field(..., min_length=8, max_length=12)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
