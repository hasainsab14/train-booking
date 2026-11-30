"""SQLite storage: schema, seed data, connections and transactions.

Concurrency model
-----------------
* Every write runs inside ``BEGIN IMMEDIATE``, which takes SQLite's write lock
  up front, so two bookings can never interleave their "check seats" and
  "insert seats" steps.
* As a second line of defence, a partial UNIQUE index on
  (train_id, travel_date, seat_no) WHERE active = 1 makes double-booking a
  seat impossible at the database level, even if application logic is wrong.

Seed data is a mock UAE network for the concept prototype: station codes,
timetables and fares are illustrative, not official Etihad Rail data.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DEFAULT_DB = Path(__file__).resolve().parent.parent / "train.db"

# Bump when the schema or seed changes; an older database file is rebuilt.
SCHEMA_VERSION = 2

TABLES = ["booked_seats", "bookings", "trains", "stations"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS stations (
    code    TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    name_ar TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trains (
    id              INTEGER PRIMARY KEY,
    number          TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    origin          TEXT NOT NULL REFERENCES stations(code),
    destination     TEXT NOT NULL REFERENCES stations(code),
    depart_time     TEXT NOT NULL,          -- HH:MM
    duration_min    INTEGER NOT NULL,
    coaches         INTEGER NOT NULL,
    seats_per_coach INTEGER NOT NULL,
    fare            INTEGER NOT NULL        -- Economy fare per seat, AED
);

CREATE TABLE IF NOT EXISTS bookings (
    pnr           TEXT PRIMARY KEY,
    train_id      INTEGER NOT NULL REFERENCES trains(id),
    travel_date   TEXT NOT NULL,            -- YYYY-MM-DD
    contact_email TEXT NOT NULL,
    total_fare    INTEGER NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('CONFIRMED', 'CANCELLED')),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS booked_seats (
    id             INTEGER PRIMARY KEY,
    pnr            TEXT NOT NULL REFERENCES bookings(pnr),
    train_id       INTEGER NOT NULL REFERENCES trains(id),
    travel_date    TEXT NOT NULL,
    seat_no        TEXT NOT NULL,
    travel_class   TEXT NOT NULL,
    fare           INTEGER NOT NULL,        -- price charged for this seat, AED
    passenger_name TEXT NOT NULL,
    passenger_age  INTEGER NOT NULL,
    active         INTEGER NOT NULL DEFAULT 1
);

-- The hard guarantee: one active booking per seat per train per day.
CREATE UNIQUE INDEX IF NOT EXISTS ux_seat_once
    ON booked_seats (train_id, travel_date, seat_no) WHERE active = 1;

CREATE INDEX IF NOT EXISTS ix_seats_pnr ON booked_seats (pnr);
"""

STATIONS = [
    ("AUH", "Abu Dhabi", "أبوظبي"),
    ("DXB", "Dubai", "دبي"),
    ("SHJ", "Sharjah", "الشارقة"),
    ("FUJ", "Fujairah", "الفجيرة"),
    ("DHD", "Al Dhaid", "الذيد"),
    ("RWS", "Al Ruwais", "الرويس"),
    ("MRF", "Al Mirfa", "المرفأ"),
    ("DHN", "Al Dhannah", "الظنة"),
    ("SIL", "Al Sila", "السلع"),
    ("GWF", "Ghuwaifat", "الغويفات"),
]

COACHES = 4          # C1 First, C2 Business, C3–C4 Economy
SEATS_PER_COACH = 40

# (number, name, origin, destination, depart, duration_min, economy fare AED)
_ROUTES = [
    ("ER101", "Intercity", "AUH", "DXB", "06:30", 57, 60),
    ("ER103", "Intercity", "AUH", "DXB", "09:00", 57, 60),
    ("ER105", "Intercity", "AUH", "DXB", "13:30", 57, 60),
    ("ER107", "Intercity", "AUH", "DXB", "18:00", 57, 60),
    ("ER102", "Intercity", "DXB", "AUH", "07:00", 57, 60),
    ("ER104", "Intercity", "DXB", "AUH", "10:30", 57, 60),
    ("ER106", "Intercity", "DXB", "AUH", "15:00", 57, 60),
    ("ER108", "Intercity", "DXB", "AUH", "19:30", 57, 60),
    ("ER201", "East Coast", "AUH", "FUJ", "08:00", 105, 110),
    ("ER202", "East Coast", "FUJ", "AUH", "16:00", 105, 110),
    ("ER301", "Northern", "DXB", "SHJ", "08:15", 25, 30),
    ("ER302", "Northern", "SHJ", "DXB", "17:45", 25, 30),
    ("ER401", "East Coast via Al Dhaid", "SHJ", "FUJ", "09:30", 60, 55),
    ("ER402", "East Coast via Al Dhaid", "FUJ", "SHJ", "14:00", 60, 55),
    ("ER403", "Northern", "SHJ", "DHD", "07:30", 30, 30),
    ("ER404", "Northern", "DHD", "SHJ", "18:30", 30, 30),
    ("ER501", "Western", "AUH", "MRF", "11:00", 75, 60),
    ("ER502", "Western", "MRF", "AUH", "17:00", 75, 60),
    ("ER503", "Western", "AUH", "DHN", "08:30", 100, 80),
    ("ER504", "Western", "DHN", "AUH", "18:15", 100, 80),
    ("ER505", "Western", "AUH", "RWS", "07:15", 115, 90),
    ("ER506", "Western", "RWS", "AUH", "16:15", 115, 90),
    ("ER507", "Western", "AUH", "SIL", "06:00", 160, 125),
    ("ER508", "Western", "SIL", "AUH", "15:00", 160, 125),
    ("ER509", "Western", "AUH", "GWF", "06:45", 180, 140),
    ("ER510", "Western", "GWF", "AUH", "14:30", 180, 140),
]

TRAINS = [(n, name, o, d, t, dur, COACHES, SEATS_PER_COACH, fare) for n, name, o, d, t, dur, fare in _ROUTES]


def db_path() -> str:
    """Resolved at call time so tests can point TRAIN_DB at a temp file."""
    return os.environ.get("TRAIN_DB", str(DEFAULT_DB))


def connect() -> sqlite3.Connection:
    # isolation_level=None => autocommit; we issue BEGIN/COMMIT ourselves.
    conn = sqlite3.connect(db_path(), isolation_level=None, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def write_txn(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Serialised write transaction (takes the DB write lock immediately)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def init_db() -> None:
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            # Demo data only: rebuild an out-of-date database rather than migrate it.
            conn.execute("PRAGMA foreign_keys = OFF")
            for table in TABLES:
                conn.execute(f"DROP TABLE IF EXISTS {table}")
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.executescript(SCHEMA)
        with write_txn(conn):
            if conn.execute("SELECT COUNT(*) FROM stations").fetchone()[0] == 0:
                conn.executemany("INSERT INTO stations VALUES (?, ?, ?)", STATIONS)
                conn.executemany(
                    "INSERT INTO trains (number, name, origin, destination, depart_time,"
                    " duration_min, coaches, seats_per_coach, fare)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    TRAINS,
                )
    finally:
        conn.close()
