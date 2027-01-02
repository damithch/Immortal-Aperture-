// Today screen: how much is left to spend, tap-to-log buttons, today's entries, the last 7 days.
import { api } from './api.js';
import { categoryLook, countAll, dayName, esc, fmt, problemTile, rs, svg, title, toast, tween } from './ui.js';
import { openAddForm } from './add.js';

let state = null; // the last /api/today answer

function entryHtml(t, isNew = false) {
  const look = categoryLook(t.type === 'income' ? 'income' : t.category);
  const where = t.from_parents ? (t.type === 'income' ? 'From parents' : 'Paid by parents') : title(t.wallet || 'No wallet');
  const extra = [where, t.project && `Project: ${esc(t.project)}`, t.note && esc(t.note)].filter(Boolean).join(' · ');
  const sign = t.type === 'income' ? '+ ' : '− ';
  return `<div class="item${isNew ? ' new' : ''}"><span class="ico" style="background:${look.bg}">${svg(look.icon, look.fg)}</span>
    <span class="t"><b>${title(t.category)}</b><span>${extra}</span></span><span class="a num">${sign}${rs(t.amount)}</span></div>`;
}

function gauge(left, daily) {
  const pct = daily > 0 ? Math.round((left / daily) * 100) : 0;
  const colour = pct < 20 ? '#FF6B3D' : '#2A1C40';
  return `<svg width="170" height="100" viewBox="0 0 170 100" aria-hidden="true">
    <path d="M15 90 A70 70 0 0 1 155 90" fill="none" stroke="rgba(42,28,64,.12)" stroke-width="16" stroke-linecap="round"/>
    <path class="gauge-path" id="gauge" d="M15 90 A70 70 0 0 1 155 90" fill="none" stroke="${colour}" stroke-width="16" stroke-linecap="round" pathLength="100" stroke-dasharray="100" stroke-dashoffset="100"/>
    <text x="85" y="84" text-anchor="middle" fill="#1C1230" font-family="Unbounded" font-weight="700" font-size="20" id="gaugePct">${pct}%</text></svg>`;
}

function budgetTile(budget, message) {
  if (!budget) {
    return `<div class="tile on-lilac s7 pop"><div class="lbl">You can still spend today</div>
      <p style="margin:12px 0 0;font-weight:600">${esc(message || 'No budget yet.')}</p>
      <p class="note">Set it once from the command line or your assistant: set-budget, then add-wallet.</p></div>`;
  }
  const income = budget.days_until_income === 1 ? 'Next money tomorrow' : `Next money in ${budget.days_until_income} days`;
  const runway = budget.runway_days == null ? 'No spending yet' : `Runway ${fmt(budget.runway_days)} days`;
  return `<div class="tile on-lilac s7 pop" style="animation-delay:.05s">
    <div class="lbl">You can still spend today</div>
    <div class="row between" style="margin-top:10px;gap:16px">
      <div class="big num"><small>Rs</small><span id="leftNum">0</span></div>${gauge(budget.left, budget.safe_to_spend)}</div>
    <div class="row" style="margin-top:18px">
      <span class="pill">Daily budget ${rs(budget.safe_to_spend)}</span>
      <span class="pill">Spent <span class="num" id="spentNum">${rs(budget.spent)}</span></span>
      <span class="pill">${runway}</span>
      <span class="pill lime">${income}</span>
    </div></div>`;
}

function quickTile(quick) {
  const buttons = quick.map((q, i) => {
    const look = categoryLook(q.category);
    return `<button class="qbtn" type="button" data-quick="${i}" style="background:${look.bg}">${svg(look.icon, look.fg)}<b>${title(q.category)}</b><span class="num">${rs(q.amount)}</span></button>`;
  }).join('');
  return `<div class="tile s5 pop" style="animation-delay:.12s">
    <div class="lbl" style="margin-bottom:12px">${quick.length ? 'Tap to log what you just spent' : 'Log your first spending'}</div>
    <div class="quick">${buttons}<button class="qbtn add" type="button" id="addOther">${svg('other', '#CDF24B')}<b>Something else</b><span>Spent or received</span></button></div></div>`;
}

function weekTile(week, daily) {
  const most = Math.max(daily || 0, ...week.map((d) => d.spent), 1) * 1.15;
  const bars = week.map((d, i) => {
    const last = i === week.length - 1;
    const cls = last ? 'today' : (daily && d.spent > daily ? 'over' : '');
    return `<div class="b"><i class="${cls}" style="height:${(d.spent / most) * 120}px;animation-delay:${0.3 + i * 0.06}s" title="${dayName(d.date, 'long')}: ${rs(d.spent)}"></i><small>${dayName(d.date)}</small></div>`;
  }).join('');
  const cap = daily ? `<div class="cap" style="bottom:${20 + (daily / most) * 120}px"></div>` : '';
  return `<div class="tile s5 pop" style="animation-delay:.26s">
    <div class="row between"><h3 style="font-size:18px">Last 7 days</h3><span class="lbl">${daily ? 'Dashed line is your daily budget' : 'What you spent each day'}</span></div>
    <div class="week" style="margin-top:16px">${cap}${bars}</div></div>`;
}

function listTile(entries) {
  const body = entries.length ? entries.map((t) => entryHtml(t)).join('') : '<p class="empty">Nothing logged today yet.</p>';
  return `<div class="tile s7 pop" style="animation-delay:.19s">
    <div class="row between"><h3 style="font-size:18px">Today</h3><span class="lbl">Newest first</span></div>
    <div class="list" id="todayList" style="margin-top:8px">${body}</div></div>`;
}

function setGauge(left, daily) {
  const pct = daily > 0 ? Math.round((left / daily) * 100) : 0;
  const path = document.getElementById('gauge');
  if (!path) return;
  requestAnimationFrame(() => path.setAttribute('stroke-dashoffset', String(100 - pct)));
  path.setAttribute('stroke', pct < 20 ? '#FF6B3D' : '#2A1C40');
  document.getElementById('gaugePct').textContent = `${pct}%`;
}

function draw(data) {
  const body = document.getElementById('todayBody');
  const b = data.budget;
  document.getElementById('h-today').textContent = new Date(`${data.date}T00:00:00`).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });
  body.innerHTML = budgetTile(b, data.message) + quickTile(data.quick) + listTile(data.entries) + weekTile(data.week, b && b.safe_to_spend);
  countAll(body);
  if (b) { tween(document.getElementById('leftNum'), 0, b.left, '', 1200); setGauge(b.left, b.safe_to_spend); }
  body.querySelectorAll('[data-quick]').forEach((button) => button.addEventListener('click', () => quickLog(data.quick[+button.dataset.quick], button)));
  document.getElementById('addOther').addEventListener('click', () => openAddForm(data, afterSave));
}

// A tap saves straight away (to the default wallet), then the numbers animate to the new total.
async function quickLog(pick, button) {
  button.disabled = true;
  try {
    const saved = await api.addTransaction({ type: 'expense', amount: pick.amount, category: pick.category });
    afterSave(saved);
    toast(`Logged ${pick.category}, ${rs(pick.amount)}`);
  } catch (problem) {
    toast(problem.message);
  } finally {
    button.disabled = false;
  }
}

async function afterSave(saved) {
  const before = state && state.budget ? state.budget.left : 0;
  const list = document.getElementById('todayList');
  if (list && saved.date === state.date) {
    list.querySelector('.empty')?.remove();
    list.insertAdjacentHTML('afterbegin', entryHtml(saved, true));
  }
  state = await api.today();
  const b = state.budget;
  if (b) {
    tween(document.getElementById('leftNum'), before, b.left);
    document.getElementById('spentNum').textContent = rs(b.spent);
    setGauge(b.left, b.safe_to_spend);
  }
}

export async function load() {
  try {
    state = await api.today();
    draw(state);
  } catch (problem) {
    document.getElementById('todayBody').innerHTML = problemTile(problem.message);
  }
}
