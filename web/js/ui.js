// Small helpers every screen shares: number formatting, safe HTML, icons, animations, toast.

export const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
export const fmt = (n) => Math.round(n).toLocaleString('en-US');
export const rs = (n) => (n < 0 ? '− Rs ' : 'Rs ') + fmt(Math.abs(n));
export const short = (n) => {
  const a = Math.abs(n);
  if (a >= 1e6) return `Rs ${+(n / 1e6).toFixed(a >= 1e7 ? 0 : 1)}M`;
  if (a >= 1e3) return `Rs ${Math.round(n / 1e3)}k`;
  return rs(n);
};

// Everything that came from the database (categories, notes, wallet names) goes through esc()
// before it's put into HTML, so typed text can never run as code on the page.
export const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const title = (text) => esc(String(text ?? '').replace(/^./, (c) => c.toUpperCase()));

const PATHS = {
  today: '<path d="M12 3v2M12 19v2M5 12H3M21 12h-2M6.3 6.3 4.9 4.9M19.1 19.1l-1.4-1.4M6.3 17.7l-1.4 1.4M19.1 4.9l-1.4 1.4"/><circle cx="12" cy="12" r="4"/>',
  wallets: '<rect x="3" y="6" width="18" height="14" rx="3"/><path d="M3 10h18M16 15h2"/>',
  money: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  summary: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  goals: '<path d="m3 20 6-11 4 6 3-4 5 9z"/>',
  food: '<path d="M4 3v8a3 3 0 0 0 6 0V3M7 3v18M17 3c-2 2-3 5-3 8h3v10"/>',
  transport: '<rect x="4" y="3" width="16" height="15" rx="3"/><path d="M4 11h16M8 18v3M16 18v3"/>',
  tea: '<path d="M4 8h12v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zM16 10h2a2 2 0 0 1 0 4h-2M8 3v2M12 3v2"/>',
  income: '<path d="M12 5v14M6 13l6 6 6-6"/>',
  other: '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>',
  swap: '<path d="M7 7h13l-3-3M17 17H4l3 3"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
};
const ALIASES = { bus: 'transport', travel: 'transport', lunch: 'food', dinner: 'food', coffee: 'tea', salary: 'income' };
export const svg = (name, colour = 'currentColor') => `<svg viewBox="0 0 24 24" fill="none" stroke="${colour}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${PATHS[name] || PATHS.other}</svg>`;

// Each category gets a steady pastel and ink colour, picked from its name.
const SWATCHES = [['#FFE3D8', '#FF6B3D'], ['#DCEBFF', '#4F9DFF'], ['#F0F9C9', '#7A9A12'], ['#EEE8F7', '#6B4FA0'], ['#D9F7EA', '#138A5E'], ['#FFF1CC', '#B07A00']];
export function categoryLook(category) {
  const key = String(category || '').toLowerCase();
  let hash = 0;
  for (const ch of key) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  const [bg, fg] = SWATCHES[hash % SWATCHES.length];
  const icon = PATHS[key] ? key : (ALIASES[key] || 'other');
  return { bg, fg, icon };
}
export const BAR_COLOURS = ['#FF6B3D', '#4F9DFF', '#34D399', '#CDF24B', '#6B4FA0', '#F5C542'];

// Numbers count up from 0 when a screen opens.
export function countUp(el, to, prefix = 'Rs ') {
  if (reduceMotion.matches) { el.textContent = prefix + fmt(to); return; }
  tween(el, 0, to, prefix, 1200);
}
export function tween(el, from, to, prefix = '', ms = 700) {
  if (reduceMotion.matches) { el.textContent = prefix + fmt(to); return; }
  const start = performance.now();
  const step = (now) => {
    const p = Math.min(1, (now - start) / ms);
    const eased = 1 - Math.pow(1 - p, 3);
    el.textContent = prefix + fmt(from + (to - from) * eased);
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
export function countAll(root) {
  root.querySelectorAll('[data-count]').forEach((el) => countUp(el, +el.dataset.count, el.dataset.prefix ?? 'Rs '));
}

let toastTimer;
export function toast(message) {
  const el = document.getElementById('toast');
  el.textContent = message;
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 2200);
}

export const monthName = (ym) => new Date(`${ym}-01T00:00:00`).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
export const dayName = (iso, style = 'short') => new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { weekday: style });
export const niceDate = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
export const problemTile = (message) => `<div class="tile s12 pop"><p class="empty" style="margin:0">${esc(message)}</p></div>`;
