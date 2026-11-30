"""Booking business logic, independent of HTTP so it can be tested directly."""

from __future__ import annotations

import secrets
import sqlite3
import string
from datetime import date, datetime, timedelta

from . import db
from .schemas import BookingRequest

BOOKING_WINDOW_DAYS = 120
PNR_ALPHABET = string.ascii_uppercase + string.digits


class BookingError(Exception):
    def __init__(self, status: int, message: str, seats: list[str] | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.seats = seats or []


# ---------- helpers ----------

def seat_numbers(coaches: int, seats_per_coach: int) -> list[str]:
    return [f"C{c}-{s:02d}" for c in range(1, coaches + 1) for s in range(1, seats_per_coach + 1)]


# Coach 1 is First, coach 2 Business, the rest Economy; price = Economy fare x multiplier.
CLASS_BY_COACH = {1: ("First", 3.0), 2: ("Business", 1.8)}
ECONOMY = ("Economy", 1.0)


def coach_class(coach: int, base_fare: int) -> tuple[str, int]:
    """(travel class, price in AED) for a coach number."""
    name, multiplier = CLASS_BY_COACH.get(coach, ECONOMY)
    return name, int(round(base_fare * multiplier))


def seat_class(seat_no: str, base_fare: int) -> tuple[str, int]:
    return coach_class(int(seat_no.split("-")[0][1:]), base_fare)


def _train_row(conn: sqlite3.Connection, train_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM trains WHERE id = ?", (train_id,)).fetchone()
    if row is None:
        raise BookingError(404, "Train not found")
    return row


def _train_dict(row: sqlite3.Row, booked: int = 0) -> dict:
    dep = datetime.strptime(row["depart_time"], "%H:%M")
    arr = dep + timedelta(minutes=row["duration_min"])
    total = row["coaches"] * row["seats_per_coach"]
    return {
        "id": row["id"],
        "number": row["number"],
        "name": row["name"],
        "origin": row["origin"],
        "destination": row["destination"],
        "depart_time": row["depart_time"],
        "arrive_time": arr.strftime("%H:%M"),
        "arrive_day_offset": (arr.date() - dep.date()).days,
        "duration_min": row["duration_min"],
        "fare": row["fare"],
        "total_seats": total,
        "available_seats": total - booked,
    }


def check_travel_date(d: date) -> None:
    today = date.today()
    if d < today:
        raise BookingError(422, "Travel date is in the past")
    if d > today + timedelta(days=BOOKING_WINDOW_DAYS):
        raise BookingError(422, f"Bookings open only {BOOKING_WINDOW_DAYS} days in advance")


def _booked_seats(conn: sqlite3.Connection, train_id: int, travel_date: str) -> set[str]:
    rows = conn.execute(
        "SELECT seat_no FROM booked_seats WHERE train_id = ? AND travel_date = ? AND active = 1",
        (train_id, travel_date),
    )
    return {r["seat_no"] for r in rows}


# ---------- queries ----------

def list_stations(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT code, name, name_ar FROM stations ORDER BY name")]


def search_trains(conn: sqlite3.Connection, origin: str, destination: str, travel_date: date) -> list[dict]:
    if origin == destination:
        raise BookingError(422, "Origin and destination must differ")
    check_travel_date(travel_date)
    rows = conn.execute(
        """
        SELECT t.*, (
            SELECT COUNT(*) FROM booked_seats s
            WHERE s.train_id = t.id AND s.travel_date = ? AND s.active = 1
        ) AS booked
        FROM trains t
        WHERE t.origin = ? AND t.destination = ?
        ORDER BY t.depart_time
        """,
        (travel_date.isoformat(), origin, destination),
    ).fetchall()
    return [_train_dict(r, r["booked"]) for r in rows]


def seat_map(conn: sqlite3.Connection, train_id: int, travel_date: date) -> dict:
    train = _train_row(conn, train_id)
    check_travel_date(travel_date)
    taken = _booked_seats(conn, train_id, travel_date.isoformat())
    coaches = []
    for c in range(1, train["coaches"] + 1):
        seats = [
            {"seat_no": f"C{c}-{s:02d}", "booked": f"C{c}-{s:02d}" in taken}
            for s in range(1, train["seats_per_coach"] + 1)
        ]
        travel_class, fare = coach_class(c, train["fare"])
        coaches.append({"coach": f"C{c}", "travel_class": travel_class, "fare": fare, "seats": seats})
    return {"train_id": train_id, "travel_date": travel_date, "coaches": coaches}


def get_booking(conn: sqlite3.Connection, pnr: str, email: str) -> dict:
    b = conn.execute("SELECT * FROM bookings WHERE pnr = ?", (pnr.upper(),)).fetchone()
    # Same error for "no such PNR" and "wrong email" so PNRs can't be probed.
    if b is None or b["contact_email"].lower() != email.lower():
        raise BookingError(404, "No booking found for that PNR and email")
    train = _train_row(conn, b["train_id"])
    booked = len(_booked_seats(conn, b["train_id"], b["travel_date"]))
    passengers = conn.execute(
        "SELECT passenger_name AS name, passenger_age AS age, seat_no, travel_class, fare"
        " FROM booked_seats WHERE pnr = ? ORDER BY seat_no",
        (b["pnr"],),
    ).fetchall()
    return {
        "pnr": b["pnr"],
        "status": b["status"],
        "train": _train_dict(train, booked),
        "travel_date": b["travel_date"],
        "contact_email": b["contact_email"],
        "total_fare": b["total_fare"],
        "passengers": [dict(p) for p in passengers],
        "created_at": b["created_at"],
    }


# ---------- commands ----------

def _new_pnr(conn: sqlite3.Connection) -> str:
    while True:
        pnr = "".join(secrets.choice(PNR_ALPHABET) for _ in range(8))
        if conn.execute("SELECT 1 FROM bookings WHERE pnr = ?", (pnr,)).fetchone() is None:
            return pnr


def create_booking(conn: sqlite3.Connection, req: BookingRequest) -> dict:
    train = _train_row(conn, req.train_id)
    check_travel_date(req.travel_date)
    valid = set(seat_numbers(train["coaches"], train["seats_per_coach"]))
    requested = [p.seat_no for p in req.passengers]
    bad = [s for s in requested if s not in valid]
    if bad:
        raise BookingError(422, "Seat does not exist on this train", bad)

    travel_date = req.travel_date.isoformat()
    try:
        with db.write_txn(conn):
            # Under the write lock nobody else can book between this check and the insert.
            clash = sorted(set(requested) & _booked_seats(conn, req.train_id, travel_date))
            if clash:
                raise BookingError(409, "Some seats were just booked by someone else", clash)
            pnr = _new_pnr(conn)
            priced = [(p, *seat_class(p.seat_no, train["fare"])) for p in req.passengers]
            conn.execute(
                "INSERT INTO bookings (pnr, train_id, travel_date, contact_email, total_fare, status)"
                " VALUES (?, ?, ?, ?, ?, 'CONFIRMED')",
                (pnr, req.train_id, travel_date, req.contact_email, sum(fare for _, _, fare in priced)),
            )
            conn.executemany(
                "INSERT INTO booked_seats (pnr, train_id, travel_date, seat_no, travel_class, fare,"
                " passenger_name, passenger_age) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (pnr, req.train_id, travel_date, p.seat_no, cls, fare, p.name, p.age)
                    for p, cls, fare in priced
                ],
            )
    except sqlite3.IntegrityError as exc:  # unique index fired: still a seat clash
        raise BookingError(409, "Some seats were just booked by someone else", requested) from exc
    return get_booking(conn, pnr, req.contact_email)


def cancel_booking(conn: sqlite3.Connection, pnr: str, email: str) -> dict:
    pnr = pnr.upper()
    with db.write_txn(conn):
        b = conn.execute("SELECT * FROM bookings WHERE pnr = ?", (pnr,)).fetchone()
        if b is None or b["contact_email"].lower() != email.lower():
            raise BookingError(404, "No booking found for that PNR and email")
        if b["status"] == "CANCELLED":
            raise BookingError(409, "Booking is already cancelled")
        conn.execute("UPDATE bookings SET status = 'CANCELLED' WHERE pnr = ?", (pnr,))
        conn.execute("UPDATE booked_seats SET active = 0 WHERE pnr = ?", (pnr,))
    return get_booking(conn, pnr, email)
