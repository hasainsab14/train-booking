# Etihad Rail · Passenger Booking (concept prototype)

> Concept prototype. Not affiliated with Etihad Rail. Stations, timetables and fares are illustrative.

A one-page passenger booking app for a UAE intercity rail network. One React page handles **search → pick train → pick seats (by class) → passenger details → confirmation**, plus **look up / cancel a booking**. A FastAPI backend stores everything in SQLite and makes sure **a seat can never be sold twice**, even when many people book at once.

| Seat selection (desktop) | Booking lookup (phone) |
|---|---|
| ![Seat map with First, Business and Economy coaches and a trip summary](docs/seat-selection.jpg) | ![Confirmed booking on a phone-width screen](docs/booking-mobile.jpg) |

## Features

- **Search** 10 UAE stations, shown in English and Arabic (e.g. Abu Dhabi · أبوظبي), up to 120 days ahead.
- **Compare trains:** departure, arrival, duration, "from" fare in AED and seats left.
- **Travel classes:** coach C1 is First (3× the Economy fare), C2 is Business (1.8×) and C3–C4 are Economy. Each seat is priced by its coach.
- **Seat map** with live availability. Book up to 6 seats in one booking.
- **Instant confirmation** with a PNR. **Look up or cancel** a booking with PNR + email; cancelling releases the seats.
- **Responsive** design for phone and desktop, with light and dark themes.

## Architecture

```
┌────────────────────────── Browser (single page) ──────────────────────────┐
│  React 18 (Vite)                                                          │
│  ① Search → ② Train list → ③ Seat map (by class) → ④ Passengers → ✓ PNR   │
│  Sidebar: trip summary (per-seat prices) · Manage booking                 │
└───────────────────────────────┬───────────────────────────────────────────┘
                                │ JSON over /api  (Vite proxy in dev,
                                │ same origin in prod)
┌───────────────────────────────▼───────────────────────────────────────────┐
│  FastAPI (uvicorn)                                                        │
│  main.py     HTTP routes, errors → JSON, serves frontend/dist             │
│  schemas.py  Pydantic models (email/seat format, 1–6 passengers, unique)  │
│  service.py  Rules: date window, seat exists, class pricing, book, cancel │
│  db.py       SQLite schema + UAE seed, connections, BEGIN IMMEDIATE txns  │
└───────────────────────────────┬───────────────────────────────────────────┘
                                │
                     SQLite (WAL) — backend/train.db
   stations · trains · bookings · booked_seats (class + price per seat)
   UNIQUE (train_id, travel_date, seat_no) WHERE active = 1
```

### How double booking is prevented

1. **Serialised writes.** `create_booking` runs in `BEGIN IMMEDIATE`, which takes SQLite's write lock before it checks seats. The check and the insert happen with nobody else writing in between.
2. **Database guarantee.** A partial unique index on `booked_seats(train_id, travel_date, seat_no) WHERE active = 1` rejects a second active row for the same seat, even if the application logic has a bug. That error becomes a `409`.
3. **Clear conflict response.** A `409` lists the seats that were taken. The UI reloads the seat map, drops those seats from your selection and asks you to choose again.
4. **Cancelling** sets `active = 0` on the seat rows, so the seats become bookable again and the history is kept.

`tests/test_api.py::test_concurrent_bookings_never_double_book` starts 20 threads that all try to book the same seat. Exactly one succeeds.

## API

| Method | Path | Purpose |
|---|---|---|
| GET  | `/api/stations` | List stations (English + Arabic names) |
| GET  | `/api/trains/search?origin=AUH&destination=DXB&date=YYYY-MM-DD` | Trains with "from" fare and seats left |
| GET  | `/api/trains/{id}/seats?date=YYYY-MM-DD` | Seat map by coach, with class and price |
| POST | `/api/bookings` | Book seats → `201` with PNR, `409` on seat clash |
| GET  | `/api/bookings/{pnr}?email=…` | Look up a booking (needs the matching email) |
| POST | `/api/bookings/{pnr}/cancel` `{contact_email}` | Cancel and release seats |

Interactive docs: http://127.0.0.1:8000/docs

## Run it

Requires Python 3.10+ and Node 18+.

**Backend** (terminal 1):

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

The database is created and seeded the first time the backend starts (10 stations, 26 trains). A database file from an older version is rebuilt automatically. Delete `backend/train.db` to reset it.

**Frontend** (terminal 2):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

**Single-process option:** run `npm run build` in `frontend/`, then start uvicorn. FastAPI serves the built page at http://127.0.0.1:8000.

**Tests** (with the virtual environment active):

```bash
cd backend && pytest -q
```

## Assumptions

- **Network and timetable are mock data.** The station list follows publicly reported passenger cities (Abu Dhabi, Dubai, Sharjah, Fujairah, Al Dhaid, Al Ruwais, Al Mirfa, Al Dhannah, Al Sila, Ghuwaifat). The three-letter codes, train numbers, departure times and fares are invented. Abu Dhabi–Dubai (57 min) and Abu Dhabi–Fujairah (105 min) follow publicly reported journey times; other durations are estimates.
- **Routes are direct origin → destination pairs.** Intermediate stops are not modelled.
- **Classes are assigned by coach:** C1 First, C2 Business, others Economy. Every coach has 40 seats in a 2+2 layout.
- **Prices are whole dirhams (AED)**, with no taxes, discounts or child fares.
- **No real payment.** A booking is confirmed as soon as the seats are secured.
- Arabic station names should be checked against official sources before any real use.

## Design decisions & trade-offs

| Decision | Why | Trade-off / what changes at scale |
|---|---|---|
| SQLite + `BEGIN IMMEDIATE` + partial unique index | Zero setup, and correctness is guaranteed by the database, not just the code | One writer at a time. For high traffic, move to PostgreSQL with `SELECT … FOR UPDATE` and keep the same unique index |
| Class derived from coach number, price stored per booked seat | Simple rule, and a later fare change doesn't alter past bookings | Real fare rules (dynamic pricing, promotions) would need a fares table |
| PNR + email instead of user accounts | Fastest path to a usable flow, and PNRs can't be probed without the email | No booking history per customer. UAE Pass or account sign-in is a next step |
| No seat hold during checkout | Keeps the model simple; conflicts are handled cleanly with a `409` | Popular trains may see more conflicts. Add a short-lived hold (e.g. 10 minutes) with expiry |
| Business logic in `service.py`, separate from HTTP | Unit-testable, and the same rules can serve a mobile app or kiosk | — |
| One page with progressive steps | Fewer drop-offs, and the summary stays visible | A very complex flow (add-ons, meals) would need careful design to stay on one page |
| Rebuild the demo database when the schema version changes | No migration tooling needed for a prototype | Production needs real migrations (e.g. Alembic) |

## What I'd do next

1. Full Arabic interface with right-to-left layout and a language switch.
2. Online payment, plus email/SMS e-tickets with a QR code.
3. Sign-in (e.g. UAE Pass) and a "My trips" page.
4. Seat hold during checkout, intermediate stops, and child and family fares.
5. PostgreSQL, structured logging, monitoring and load testing; CI running the test suite on every change.
6. Accessibility audit (keyboard seat selection, screen-reader labels for the seat map).

## Project layout

```
backend/
  app/db.py         schema, UAE seed data, connections, transactions
  app/schemas.py    Pydantic request/response models
  app/service.py    booking rules and class pricing (no HTTP), unit-testable
  app/main.py       FastAPI routes + static hosting of the React build
  tests/test_api.py flow, validation, class pricing and concurrency tests
frontend/
  src/App.jsx       the whole one-page UI
  src/api.js        fetch wrapper with error normalisation
  src/styles.css    responsive styles with light and dark themes
  vite.config.js    dev server + /api proxy
docs/               screenshots
```
