"""Request/response models (Pydantic v2)."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field, field_validator, model_validator

MAX_PASSENGERS = 6
EMAIL_RE = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
SEAT_RE = r"^C\d{1,2}-\d{2}$"


class Station(BaseModel):
    code: str
    name: str
    name_ar: str


class TrainResult(BaseModel):
    id: int
    number: str
    name: str
    origin: str
    destination: str
    depart_time: str
    arrive_time: str
    arrive_day_offset: int
    duration_min: int
    fare: int
    total_seats: int
    available_seats: int


class Seat(BaseModel):
    seat_no: str
    booked: bool


class Coach(BaseModel):
    coach: str
    travel_class: str
    fare: int
    seats: list[Seat]


class SeatMap(BaseModel):
    train_id: int
    travel_date: date
    coaches: list[Coach]


class PassengerIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    age: int = Field(ge=1, le=120)
    seat_no: str = Field(pattern=SEAT_RE)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v


class BookingRequest(BaseModel):
    train_id: int
    travel_date: date
    contact_email: str = Field(pattern=EMAIL_RE, max_length=120)
    passengers: list[PassengerIn] = Field(min_length=1, max_length=MAX_PASSENGERS)

    @model_validator(mode="after")
    def unique_seats(self) -> "BookingRequest":
        seats = [p.seat_no for p in self.passengers]
        if len(seats) != len(set(seats)):
            raise ValueError("each passenger needs a different seat")
        return self


class CancelRequest(BaseModel):
    contact_email: str = Field(pattern=EMAIL_RE, max_length=120)


class PassengerOut(BaseModel):
    name: str
    age: int
    seat_no: str
    travel_class: str
    fare: int


class Booking(BaseModel):
    pnr: str
    status: str
    train: TrainResult
    travel_date: date
    contact_email: str
    total_fare: int
    passengers: list[PassengerOut]
    created_at: str
