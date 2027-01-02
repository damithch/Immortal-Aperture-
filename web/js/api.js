// Talks to the Python API under /api/. Every call sends the sign-in cookie; a 401 means the
// browser isn't signed in (or the token changed), so the page goes back to the sign-in screen.

export class SignedOut extends Error {}

async function request(method, path, body) {
  const response = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: body ? { 'content-type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await response.json(); } catch { /* empty or not JSON */ }
  if (response.status === 401 && path !== '/api/login') {
    window.dispatchEvent(new Event('aperture:signed-out'));
    throw new SignedOut('Sign in first.');
  }
  if (!response.ok) throw new Error((data && data.error) || `Request failed (${response.status}).`);
  return data;
}

export const api = {
  session: () => request('GET', '/api/session'),
  login: (token) => request('POST', '/api/login', { token }),
  logout: () => request('POST', '/api/logout'),
  today: () => request('GET', '/api/today'),
  wallets: () => request('GET', '/api/wallets'),
  month: (month) => request('GET', `/api/month?month=${encodeURIComponent(month)}`),
  year: (year) => request('GET', `/api/year?year=${encodeURIComponent(year)}`),
  goals: () => request('GET', '/api/goals'),
  forecast: (saving, rank) => request('GET', `/api/forecast?saving=${saving}&rank=${rank}`),
  addTransaction: (entry) => request('POST', '/api/transactions', entry),
  transfer: (move) => request('POST', '/api/transfers', move),
};
