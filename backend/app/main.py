"""FastAPI app: HTTP layer over app.service.

Run:  uvicorn app.main:app --reload   (from the backend/ folder)
"""

from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Iterator

from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db, service
from .schemas import Booking, BookingRequest, CancelRequest, SeatMap, Station, TrainResult

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Train Booking API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def get_conn() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


@app.exception_handler(service.BookingError)
async def booking_error_handler(_: Request, exc: service.BookingError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": {"message": exc.message, "seats": exc.seats}})


# Sync (def) endpoints run in FastAPI's threadpool, so blocking SQLite calls
# never stall the event loop and concurrent requests really are concurrent.

@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/stations", response_model=list[Station])
def stations(conn: sqlite3.Connection = Depends(get_conn)):
    return service.list_stations(conn)


@app.get("/api/trains/search", response_model=list[TrainResult])
def search(
    origin: str = Query(min_length=2, max_length=5),
    destination: str = Query(min_length=2, max_length=5),
    travel_date: date = Query(alias="date"),
    conn: sqlite3.Connection = Depends(get_conn),
):
    return service.search_trains(conn, origin.upper(), destination.upper(), travel_date)


@app.get("/api/trains/{train_id}/seats", response_model=SeatMap)
def seats(train_id: int, travel_date: date = Query(alias="date"), conn: sqlite3.Connection = Depends(get_conn)):
    return service.seat_map(conn, train_id, travel_date)


@app.post("/api/bookings", response_model=Booking, status_code=201)
def create_booking(req: BookingRequest, conn: sqlite3.Connection = Depends(get_conn)):
    return service.create_booking(conn, req)


@app.get("/api/bookings/{pnr}", response_model=Booking)
def get_booking(pnr: str, email: str = Query(max_length=120), conn: sqlite3.Connection = Depends(get_conn)):
    return service.get_booking(conn, pnr, email)


@app.post("/api/bookings/{pnr}/cancel", response_model=Booking)
def cancel_booking(pnr: str, body: CancelRequest, conn: sqlite3.Connection = Depends(get_conn)):
    return service.cancel_booking(conn, pnr, body.contact_email)


# Serve the built React app (npm run build) from the same origin, if present.
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
