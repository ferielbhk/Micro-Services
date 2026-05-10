from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


class ReservationBase(BaseModel):
    user_id: int
    room_id: int
    start_date: date
    end_date: date
    status: str = "pending"
    description: Optional[str] = None


class ReservationCreate(ReservationBase):
    @field_validator("start_date", "end_date")
    @classmethod
    def dates_must_be_in_future(cls, value: date) -> date:
        if value <= date.today():
            raise ValueError("start_date and end_date must be after today")
        return value

    @model_validator(mode="after")
    def end_date_after_start_date(self):
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        return self


class ReservationUpdate(BaseModel):
    user_id: Optional[int] = None
    room_id: Optional[int] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    status: Optional[str] = None
    description: Optional[str] = None

    @field_validator("start_date", "end_date")
    @classmethod
    def dates_must_be_in_future(cls, value: Optional[date]) -> Optional[date]:
        if value is not None and value <= date.today():
            raise ValueError("start_date and end_date must be after today")
        return value

    @model_validator(mode="after")
    def end_date_after_start_date(self):
        if self.start_date and self.end_date and self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        return self


class ReservationRead(ReservationBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


class UserSnapshotRead(BaseModel):
    id: int
    email: str
    name: str
    role: str
    model_config = ConfigDict(from_attributes=True)


class InternalMarkPaidRequest(BaseModel):
    user_id: int
    payment_id: int
