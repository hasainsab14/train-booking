import { useEffect, useState } from 'react';
import { api } from './api.js';

const MAX_PASSENGERS = 6;

function localISODate(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

const fmtDuration = (min) => `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, '0')}m`;
const fmtMoney = (n) => `AED ${n.toLocaleString('en-US')}`;
const fmtDate = (iso) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' });

// "Abu Dhabi · أبوظبي": English name with the Arabic name beside it.
function StationName({ station, code }) {
  if (!station) return <>{code}</>;
  return (
    <>
      {station.name} <span className="ar">· <bdi lang="ar">{station.name_ar}</bdi></span>
    </>
  );
}

// Price of one seat = its coach's class fare.
function seatInfo(seatMap, seatNo) {
  const coach = seatMap?.coaches.find((c) => seatNo.startsWith(`${c.coach}-`));
  return coach ? { travelClass: coach.travel_class, fare: coach.fare } : { travelClass: '', fare: 0 };
}

export default function App() {
  const [stations, setStations] = useState([]);
  const [query, setQuery] = useState({ origin: 'AUH', destination: 'DXB', date: localISODate(1) });
  const [trains, setTrains] = useState(null);
  const [train, setTrain] = useState(null);
  const [seatMap, setSeatMap] = useState(null);
  const [selected, setSelected] = useState([]); // seat numbers, in click order
  const [passengers, setPassengers] = useState({}); // seat_no -> {name, age}
  const [email, setEmail] = useState('');
  const [booking, setBooking] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.stations().then(setStations).catch((e) => setError(e.message));
  }, []);

  const station = (code) => stations.find((s) => s.code === code);
  const stationName = (code) => <StationName station={station(code)} code={code} />;
  const selectedTotal = selected.reduce((sum, s) => sum + seatInfo(seatMap, s).fare, 0);

  async function run(fn) {
    setError('');
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const search = (e) => {
    e.preventDefault();
    run(async () => {
      setTrain(null);
      setSeatMap(null);
      setBooking(null);
      setSelected([]);
      setTrains(await api.search(query.origin, query.destination, query.date));
    });
  };

  const chooseTrain = (t) =>
    run(async () => {
      setTrain(t);
      setSelected([]);
      setPassengers({});
      setBooking(null);
      setSeatMap(await api.seats(t.id, query.date));
    });

  const toggleSeat = (seatNo) => {
    setError('');
    setSelected((cur) => {
      if (cur.includes(seatNo)) return cur.filter((s) => s !== seatNo);
      if (cur.length >= MAX_PASSENGERS) {
        setError(`You can book up to ${MAX_PASSENGERS} seats at a time.`);
        return cur;
      }
      return [...cur, seatNo];
    });
  };

  const setPassenger = (seatNo, field, value) =>
    setPassengers((p) => ({ ...p, [seatNo]: { ...p[seatNo], [field]: value } }));

  const confirm = (e) => {
    e.preventDefault();
    run(async () => {
      try {
        const result = await api.book({
          train_id: train.id,
          travel_date: query.date,
          contact_email: email.trim(),
          passengers: selected.map((s) => ({
            seat_no: s,
            name: passengers[s]?.name ?? '',
            age: Number(passengers[s]?.age),
          })),
        });
        setBooking(result);
        setTrains(null);
        setSeatMap(null);
      } catch (err) {
        if (err.status === 409) {
          // Someone beat us to a seat: refresh the map and drop the lost seats.
          setSeatMap(await api.seats(train.id, query.date));
          setSelected((cur) => cur.filter((s) => !err.seats.includes(s)));
          throw new Error(`${err.message}: ${err.seats.join(', ')}. Please pick other seats.`);
        }
        throw err;
      }
    });
  };

  const startOver = () => {
    setBooking(null);
    setTrain(null);
    setSelected([]);
    setPassengers({});
  };

  return (
    <div className="page">
      <header className="top">
        <div className="brand">
          <span className="logo" aria-hidden>🚆</span> Etihad Rail <span className="brand-sub">Passenger Booking</span>
          <span className="badge">Concept</span>
        </div>
        <span className="tag">Search · Pick seats · Book — on one page</span>
      </header>

      <main className="layout">
        <section className="main-col">
          <form className="card search" onSubmit={search}>
            <h2><span className="step">1</span> Where are you going?</h2>
            <div className="search-grid">
              <label>
                From
                <select value={query.origin} onChange={(e) => setQuery({ ...query, origin: e.target.value })}>
                  {stations.map((s) => <option key={s.code} value={s.code}>{`${s.name} · \u2068${s.name_ar}\u2069 (${s.code})`}</option>)}
                </select>
              </label>
              <button
                type="button"
                className="swap"
                title="Swap stations"
                onClick={() => setQuery({ ...query, origin: query.destination, destination: query.origin })}
              >
                ⇄
              </button>
              <label>
                To
                <select value={query.destination} onChange={(e) => setQuery({ ...query, destination: e.target.value })}>
                  {stations.map((s) => <option key={s.code} value={s.code}>{`${s.name} · \u2068${s.name_ar}\u2069 (${s.code})`}</option>)}
                </select>
              </label>
              <label>
                Date
                <input
                  type="date"
                  value={query.date}
                  min={localISODate(0)}
                  max={localISODate(120)}
                  onChange={(e) => setQuery({ ...query, date: e.target.value })}
                  required
                />
              </label>
              <button className="primary" disabled={busy || !stations.length}>Search trains</button>
            </div>
          </form>

          {error && <div className="alert" role="alert">{error}</div>}

          {booking && <Confirmation booking={booking} stationName={stationName} onNew={startOver} />}

          {trains && (
            <section className="card">
              <h2><span className="step">2</span> Choose a train</h2>
              {trains.length === 0 ? (
                <p className="muted">No direct trains on this route. Try another pair of stations.</p>
              ) : (
                <ul className="trains">
                  {trains.map((t) => (
                    <li key={t.id} className={train?.id === t.id ? 'train active' : 'train'}>
                      <div>
                        <div className="train-name">{t.name} <span className="muted">#{t.number}</span></div>
                        <div className="times">
                          <strong>{t.depart_time}</strong>
                          <span className="line">{fmtDuration(t.duration_min)}</span>
                          <strong>{t.arrive_time}{t.arrive_day_offset > 0 && <sup>+{t.arrive_day_offset}</sup>}</strong>
                        </div>
                      </div>
                      <div className="train-meta">
                        <div className="fare"><span className="from">from</span> {fmtMoney(t.fare)}</div>
                        <div className={t.available_seats > 10 ? 'avail ok' : 'avail low'}>
                          {t.available_seats} / {t.total_seats} seats left
                        </div>
                        <button className="primary" disabled={busy || t.available_seats === 0} onClick={() => chooseTrain(t)}>
                          {train?.id === t.id ? 'Selected' : 'Select seats'}
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {seatMap && train && (
            <section className="card">
              <h2><span className="step">3</span> Pick your seats</h2>
              <div className="legend">
                <span><i className="seat-key free" /> Available</span>
                <span><i className="seat-key mine" /> Selected</span>
                <span><i className="seat-key taken" /> Booked</span>
              </div>
              <div className="coaches">
                {seatMap.coaches.map((c) => (
                  <div key={c.coach} className="coach">
                    <div className="coach-label">
                      Coach {c.coach} · {c.travel_class}
                      <div className="coach-fare">{fmtMoney(c.fare)} per seat</div>
                    </div>
                    <div className="seat-grid">
                      {c.seats.map((s, i) => {
                        const mine = selected.includes(s.seat_no);
                        return (
                          <button
                            key={s.seat_no}
                            type="button"
                            className={`seat ${s.booked ? 'taken' : mine ? 'mine' : 'free'} ${i % 4 === 1 ? 'aisle' : ''}`}
                            disabled={s.booked}
                            aria-pressed={mine}
                            title={s.seat_no}
                            onClick={() => toggleSeat(s.seat_no)}
                          >
                            {s.seat_no.split('-')[1]}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {seatMap && selected.length > 0 && (
            <form className="card" onSubmit={confirm}>
              <h2><span className="step">4</span> Passenger details</h2>
              {selected.map((s) => (
                <div key={s} className="pax-row">
                  <span className="seat-badge" title={`${seatInfo(seatMap, s).travelClass} · ${fmtMoney(seatInfo(seatMap, s).fare)}`}>{s}</span>
                  <input
                    placeholder="Full name"
                    value={passengers[s]?.name ?? ''}
                    onChange={(e) => setPassenger(s, 'name', e.target.value)}
                    maxLength={60}
                    required
                  />
                  <input
                    type="number"
                    placeholder="Age"
                    min={1}
                    max={120}
                    value={passengers[s]?.age ?? ''}
                    onChange={(e) => setPassenger(s, 'age', e.target.value)}
                    required
                  />
                  <button type="button" className="link" onClick={() => toggleSeat(s)}>Remove</button>
                </div>
              ))}
              <label className="email">
                Contact email (used to manage the booking)
                <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </label>
              <button className="primary wide" disabled={busy}>
                {busy ? 'Booking…' : `Confirm & book ${selected.length} seat${selected.length > 1 ? 's' : ''}`}
              </button>
            </form>
          )}
        </section>

        <aside className="side-col">
          {train && seatMap && !booking && (
            <div className="card summary">
              <h3>Trip summary</h3>
              <p><strong>{train.name}</strong> #{train.number}</p>
              <p>{stationName(train.origin)} → {stationName(train.destination)}</p>
              <p className="muted">{fmtDate(query.date)} · departs {train.depart_time}</p>
              <hr />
              {selected.length ? (
                <ul className="seat-lines">
                  {selected.map((s) => {
                    const info = seatInfo(seatMap, s);
                    return <li key={s}><span>{s} · {info.travelClass}</span><span>{fmtMoney(info.fare)}</span></li>;
                  })}
                </ul>
              ) : (
                <p>Seats: <span className="muted">none yet</span></p>
              )}
              <p className="total">Total <span>{fmtMoney(selectedTotal)}</span></p>
            </div>
          )}
          <ManageBooking stationName={stationName} />
        </aside>
      </main>

      <footer className="disclaimer">
        Concept prototype. Not affiliated with Etihad Rail. Stations, timetables and fares are illustrative.
      </footer>
    </div>
  );
}

function Confirmation({ booking, stationName, onNew }) {
  const t = booking.train;
  return (
    <section className={`card confirm ${booking.status === 'CANCELLED' ? 'cancelled' : ''}`}>
      <div className="confirm-head">
        <div>
          <div className="muted">PNR</div>
          <div className="pnr">{booking.pnr}</div>
        </div>
        <span className={`status ${booking.status.toLowerCase()}`}>{booking.status}</span>
      </div>
      <p>
        <strong>{t.name}</strong> #{t.number} · {stationName(t.origin)} {t.depart_time} → {stationName(t.destination)}{' '}
        {t.arrive_time}{t.arrive_day_offset > 0 && ` (+${t.arrive_day_offset}d)`}
      </p>
      <p className="muted">{fmtDate(booking.travel_date)} · {booking.contact_email}</p>
      <table>
        <thead><tr><th>Seat</th><th>Class</th><th>Passenger</th><th>Age</th><th className="num">Fare</th></tr></thead>
        <tbody>
          {booking.passengers.map((p) => (
            <tr key={p.seat_no}>
              <td>{p.seat_no}</td><td>{p.travel_class}</td><td>{p.name}</td><td>{p.age}</td>
              <td className="num">{fmtMoney(p.fare)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="total">Total paid <span>{fmtMoney(booking.total_fare)}</span></p>
      {onNew && <button className="primary" onClick={onNew}>Book another trip</button>}
    </section>
  );
}

function ManageBooking({ stationName }) {
  const [pnr, setPnr] = useState('');
  const [email, setEmail] = useState('');
  const [found, setFound] = useState(null);
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);

  async function run(fn) {
    setMsg('');
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  }

  const lookup = (e) => {
    e.preventDefault();
    setConfirming(false);
    run(async () => setFound(await api.lookup(pnr.trim(), email.trim())));
  };

  // Two-step cancel on the page itself: window.confirm() is blocked in some
  // embedded browsers and returns false, which made the button do nothing.
  const cancel = () =>
    run(async () => {
      setFound(await api.cancel(found.pnr, found.contact_email));
      setConfirming(false);
      setMsg('Booking cancelled. Its seats are free again.');
    });

  return (
    <div className="card manage">
      <h3>Manage a booking</h3>
      <form onSubmit={lookup}>
        <input placeholder="PNR" value={pnr} onChange={(e) => setPnr(e.target.value.toUpperCase())} required />
        <input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <button className="primary wide" disabled={busy}>Find booking</button>
      </form>
      {msg && <div className={found?.status === 'CANCELLED' ? 'notice small' : 'alert small'} role="status">{msg}</div>}
      {found && (
        <div className="found">
          <Confirmation booking={found} stationName={stationName} />
          {found.status === 'CONFIRMED' && !confirming && (
            <button className="danger wide" disabled={busy} onClick={() => setConfirming(true)}>Cancel booking</button>
          )}
          {found.status === 'CONFIRMED' && confirming && (
            <div className="confirm-cancel" role="group" aria-label="Confirm cancellation">
              <p>Cancel booking {found.pnr}? All its seats will be released.</p>
              <div className="confirm-actions">
                <button className="danger" disabled={busy} onClick={cancel}>{busy ? 'Cancelling…' : 'Yes, cancel'}</button>
                <button disabled={busy} onClick={() => setConfirming(false)}>Keep booking</button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
