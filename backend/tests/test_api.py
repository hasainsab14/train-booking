from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db, service
from app.main import app
from app.schemas import BookingRequest

TOMORROW = (date.today() + timedelta(days=1)).isoformat()
EMAIL = "alex@example.com"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAIN_DB", str(tmp_path / "test.db"))
    with TestClient(app) as c:  # runs lifespan -> init_db + seed
        yield c


def first_train(client) -> dict:
    res = client.get("/api/trains/search", params={"origin": "AUH", "destination": "DXB", "date": TOMORROW})
    assert res.status_code == 200
    return res.json()[0]


def book(client, train_id, seats, email=EMAIL):
    return client.post(
        "/api/bookings",
        json={
            "train_id": train_id,
            "travel_date": TOMORROW,
            "contact_email": email,
            "passengers": [{"name": f"P{i}", "age": 30, "seat_no": s} for i, s in enumerate(seats)],
        },
    )


def test_stations_and_search(client):
    assert len(client.get("/api/stations").json()) == 10
    train = first_train(client)
    assert train["available_seats"] == train["total_seats"] > 0
    assert train["origin"] == "AUH" and train["destination"] == "DXB"


def test_search_rejects_past_date_and_same_station(client):
    past = (date.today() - timedelta(days=1)).isoformat()
    assert client.get("/api/trains/search", params={"origin": "AUH", "destination": "DXB", "date": past}).status_code == 422
    assert client.get("/api/trains/search", params={"origin": "AUH", "destination": "AUH", "date": TOMORROW}).status_code == 422


def test_book_lookup_and_cancel_flow(client):
    train = first_train(client)
    res = book(client, train["id"], ["C1-01", "C1-02"])
    assert res.status_code == 201, res.text
    booking = res.json()
    assert booking["status"] == "CONFIRMED"
    assert booking["total_fare"] == round(train["fare"] * 3) * 2  # two First-class seats
    pnr = booking["pnr"]

    seats = client.get(f"/api/trains/{train['id']}/seats", params={"date": TOMORROW}).json()
    taken = {s["seat_no"] for c in seats["coaches"] for s in c["seats"] if s["booked"]}
    assert taken == {"C1-01", "C1-02"}

    # Same seat again -> conflict, names the clashing seat.
    clash = book(client, train["id"], ["C1-02", "C1-03"], email="sam@example.com")
    assert clash.status_code == 409
    assert clash.json()["detail"]["seats"] == ["C1-02"]

    # Lookup requires the matching email.
    assert client.get(f"/api/bookings/{pnr}", params={"email": "x@example.com"}).status_code == 404
    assert client.get(f"/api/bookings/{pnr.lower()}", params={"email": EMAIL.upper()}).status_code == 200

    cancelled = client.post(f"/api/bookings/{pnr}/cancel", json={"contact_email": EMAIL})
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    assert client.post(f"/api/bookings/{pnr}/cancel", json={"contact_email": EMAIL}).status_code == 409

    # Seats are released and bookable again.
    assert book(client, train["id"], ["C1-02"], email="sam@example.com").status_code == 201


def test_validation_errors(client):
    train = first_train(client)
    assert book(client, train["id"], ["C1-01", "C1-01"]).status_code == 422  # duplicate seat in request
    assert book(client, train["id"], ["C9-01"]).status_code == 422  # seat doesn't exist
    assert book(client, train["id"], [f"C1-{i:02d}" for i in range(1, 8)]).status_code == 422  # > 6 pax
    assert book(client, 9999, ["C1-01"]).status_code == 404
    assert book(client, train["id"], ["C1-01"], email="not-an-email").status_code == 422


def test_concurrent_bookings_never_double_book(client):
    """20 threads race for the same seat; exactly one may win."""
    train = first_train(client)
    req = lambda i: BookingRequest(  # noqa: E731
        train_id=train["id"],
        travel_date=TOMORROW,
        contact_email=f"user{i}@example.com",
        passengers=[{"name": f"User {i}", "age": 25, "seat_no": "C2-10"}],
    )

    def attempt(i: int) -> str:
        conn = db.connect()
        try:
            service.create_booking(conn, req(i))
            return "ok"
        except service.BookingError as e:
            return str(e.status)
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(20)))

    assert results.count("ok") == 1
    assert results.count("409") == 19


def test_travel_classes_are_priced_per_coach(client):
    train = first_train(client)
    seats = client.get(f"/api/trains/{train['id']}/seats", params={"date": TOMORROW}).json()
    classes = {c["coach"]: (c["travel_class"], c["fare"]) for c in seats["coaches"]}
    assert classes["C1"][0] == "First" and classes["C2"][0] == "Business" and classes["C3"][0] == "Economy"
    assert classes["C1"][1] > classes["C2"][1] > classes["C3"][1] == train["fare"]

    res = book(client, train["id"], ["C1-05", "C3-05"])
    assert res.status_code == 201, res.text
    pax = {p["seat_no"]: p for p in res.json()["passengers"]}
    assert pax["C1-05"]["travel_class"] == "First" and pax["C1-05"]["fare"] == classes["C1"][1]
    assert pax["C3-05"]["travel_class"] == "Economy" and pax["C3-05"]["fare"] == train["fare"]
    assert res.json()["total_fare"] == classes["C1"][1] + train["fare"]


def test_stations_have_arabic_names(client):
    stations = {s["code"]: s for s in client.get("/api/stations").json()}
    assert stations["AUH"]["name"] == "Abu Dhabi" and stations["AUH"]["name_ar"] == "أبوظبي"
