// Thin fetch wrapper: throws Error(message) with .status and .seats on failure.
async function request(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const d = data?.detail;
    let message = `Request failed (${res.status})`;
    if (typeof d === 'string') message = d;
    else if (Array.isArray(d)) message = d.map((e) => e.msg.replace(/^Value error, /, '')).join('; ');
    else if (d?.message) message = d.message;
    const err = new Error(message);
    err.status = res.status;
    err.seats = d?.seats ?? [];
    throw err;
  }
  return data;
}

const qs = (params) => new URLSearchParams(params).toString();

export const api = {
  stations: () => request('/stations'),
  search: (origin, destination, date) => request(`/trains/search?${qs({ origin, destination, date })}`),
  seats: (trainId, date) => request(`/trains/${trainId}/seats?${qs({ date })}`),
  book: (payload) => request('/bookings', { method: 'POST', body: JSON.stringify(payload) }),
  lookup: (pnr, email) => request(`/bookings/${encodeURIComponent(pnr)}?${qs({ email })}`),
  cancel: (pnr, email) =>
    request(`/bookings/${encodeURIComponent(pnr)}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ contact_email: email }),
    }),
};
