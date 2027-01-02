// Starts the page: sign-in, the tabs (Today, Wallets, Money in, Summary, Goals), and which
// screen shows. Each screen lives in its own file and has a load() that fetches its data.
import { api } from './api.js';
import { setUpAddForm } from './add.js';
import * as goals from './goals.js';
import * as money from './money.js';
import * as summary from './summary.js';
import * as today from './today.js';
import { monthName, svg } from './ui.js';
import * as wallets from './wallets.js';

const VIEWS = [['today', 'Today'], ['wallets', 'Wallets'], ['money', 'Money in'], ['summary', 'Summary'], ['goals', 'Goals']];
const thisMonth = () => {
  const d = new Date(); // the browser's own date, so the month flips at your midnight
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
};
let month = thisMonth(); // shared by Money in and Summary

function loadView(view) {
  if (view === 'today') return today.load();
  if (view === 'wallets') return wallets.load();
  if (view === 'money') return money.load(month);
  if (view === 'summary') return summary.load(month);
  return goals.load();
}

function current() {
  const view = location.hash.slice(1);
  return VIEWS.some(([key]) => key === view) ? view : 'today';
}

function show() {
  const view = current();
  document.querySelectorAll('.view').forEach((section) => section.classList.toggle('active', section.id === `v-${view}`));
  document.querySelectorAll('.tab').forEach((tab) => {
    if (tab.dataset.v === view) tab.setAttribute('aria-current', 'page'); else tab.removeAttribute('aria-current');
  });
  loadView(view);
}

function shiftMonth(step) {
  const d = new Date(`${month}-01T00:00:00`);
  d.setMonth(d.getMonth() + step);
  month = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  drawSteppers();
  show();
}

function drawSteppers() {
  document.querySelectorAll('[data-month-stepper]').forEach((el) => {
    el.innerHTML = `<button type="button" aria-label="Previous month" data-step="-1">‹</button><b>${monthName(month)}</b>
      <button type="button" aria-label="Next month" data-step="1"${month >= thisMonth() ? ' disabled' : ''}>›</button>`;
    el.querySelectorAll('[data-step]').forEach((b) => b.addEventListener('click', () => shiftMonth(+b.dataset.step)));
  });
}

function showApp(signedIn) {
  document.getElementById('signin').hidden = signedIn;
  document.getElementById('app').hidden = !signedIn;
  document.querySelector('nav.bottom').hidden = !signedIn;
  if (signedIn) show(); else document.getElementById('tokenInput').focus();
}

function setUpSignIn() {
  document.getElementById('signinForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const input = document.getElementById('tokenInput');
    const problem = document.getElementById('signinError');
    problem.textContent = '';
    try {
      await api.login(input.value);
      input.value = '';
      showApp(true);
    } catch (error) {
      problem.textContent = error.message;
    }
  });
  document.getElementById('signout').addEventListener('click', async () => {
    await api.logout();
    showApp(false);
  });
  window.addEventListener('aperture:signed-out', () => showApp(false));
}

async function start() {
  const tabs = VIEWS.map(([key, label]) => `<button class="tab" type="button" data-v="${key}">${svg(key)}${label}</button>`).join('');
  document.querySelectorAll('[data-tabs]').forEach((el) => { el.innerHTML = tabs; });
  document.querySelectorAll('.tab').forEach((tab) => tab.addEventListener('click', () => { location.hash = tab.dataset.v; }));
  addEventListener('hashchange', show);
  drawSteppers();
  summary.setUp(() => summary.load(month));
  setUpAddForm();
  setUpSignIn();
  try {
    const state = await api.session();
    if (!state.ready) document.getElementById('signinError').textContent = 'The server has no APERTURE_API_TOKEN set yet.';
    showApp(state.signed_in);
  } catch {
    showApp(false);
  }
}

start();
