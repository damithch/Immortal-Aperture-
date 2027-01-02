// Summary screen: one month (income, spending, savings, categories) or the whole year
// (stacked bars per month: what you earned, what parents gave, what you spent).
import { api } from './api.js';
import { BAR_COLOURS, countAll, monthName, problemTile, rs, short, title } from './ui.js';

let period = 'month';

function kpi(label, value, prefix = 'Rs ') {
  return `<div class="tile pop"><div class="lbl">${label}</div><div class="big num" style="font-size:32px;margin-top:6px"><span data-count="${value}" data-prefix="${prefix}">${prefix}0</span></div></div>`;
}

function monthHtml(m) {
  if (!m.has_data) return problemTile(`Nothing logged in ${monthName(m.month)} yet.`);
  const categories = Object.entries(m.categories);
  const top = Math.max(1, ...categories.map(([, v]) => v));
  const bars = categories.map(([name, amount], i) => `<div class="hb"><div class="row between"><b>${title(name)}</b><b class="num">${rs(amount)}</b></div>
    <div class="tr"><i style="width:${(amount / top) * 100}%;background:${BAR_COLOURS[i % BAR_COLOURS.length]};animation-delay:${0.15 + i * 0.08}s"></i></div></div>`).join('');
  return `<div class="kpis">${kpi('Money in', m.income)}${kpi('You spent', m.expenses)}${kpi(m.savings < 0 ? 'Overspent' : 'Saved', Math.abs(m.savings))}${kpi('Savings rate (%)', Math.round(m.savings_rate * 100), '')}</div>
    <div class="grid" style="margin-top:16px">
      <div class="tile s7 pop"><h3 style="font-size:18px">Where it went</h3><div class="bars">${bars || '<p class="empty">No spending this month.</p>'}</div></div>
      <div class="tile s5 on-sky pop"><div class="lbl">Parents' support this month</div>
        <div class="big num mid" style="margin-top:6px"><span data-count="${m.parents_gave + m.parents_paid}">Rs 0</span></div>
        <p class="note">They gave you ${rs(m.parents_gave)} and paid ${rs(m.parents_paid)} for you directly.</p></div>
    </div>`;
}

function yearHtml(y) {
  if (!y.months.length) return problemTile(`Nothing logged in ${y.year} yet.`);
  const most = Math.max(1, ...y.months.map((r) => Math.max(r.earned + r.parents_gave, r.spent + r.parents_paid)));
  const cols = y.months.map((r, i) => {
    const h = (v) => `${(v / most) * 180}px`;
    const label = new Date(`${r.month}-01T00:00:00`).toLocaleDateString('en-GB', { month: 'short' });
    return `<div class="c" title="${label}: earned ${rs(r.earned)}, parents ${rs(r.parents_gave)}, spent ${rs(r.spent)}">
      <div class="row" style="gap:3px;align-items:flex-end;height:100%;width:100%;justify-content:center;flex-wrap:nowrap">
        <div class="stk" style="animation-delay:${i * 0.05}s"><i style="height:${h(r.earned)};background:var(--lime)"></i><i style="height:${h(r.parents_gave)};background:var(--sky)"></i></div>
        <div class="stk" style="animation-delay:${0.1 + i * 0.05}s"><i style="height:${h(r.spent)};background:var(--tang)"></i><i style="height:${h(r.parents_paid)};background:#6B4FA0"></i></div>
      </div><small>${label}</small></div>`;
  }).join('');
  const t = y.totals;
  const projects = Object.entries(y.projects).map(([n, v]) => `<tr><td>${title(n)}</td><td class="num">${rs(v)}</td></tr>`).join('');
  return `<div class="kpis">${kpi('You earned', t.earned)}${kpi('Parents gave', t.parents_gave)}${kpi('You spent', t.spent)}${kpi(t.saved < 0 ? 'Overspent' : 'Saved', Math.abs(t.saved))}</div>
    <div class="grid" style="margin-top:16px">
      <div class="tile s8 pop"><div class="row between"><h3 style="font-size:18px">${y.year}, month by month</h3>
        <span class="lbl"><span style="color:#7A9A12">■</span> earned <span style="color:var(--sky)">■</span> parents gave <span style="color:var(--tang)">■</span> spent <span style="color:#6B4FA0">■</span> parents paid</span></div>
        <div class="yr" style="margin-top:18px">${cols}</div></div>
      <div class="tile s4 pop"><h3 style="font-size:18px">Client projects</h3>
        ${projects ? `<table class="totals">${projects}</table>` : '<p class="empty">No project income this year.</p>'}
        <p class="note lbl">Parents paid ${short(t.parents_paid)} for you directly this year.</p></div>
    </div>`;
}

function moveKnob() {
  const active = document.getElementById(period === 'month' ? 'pMonth' : 'pYear');
  const knob = document.getElementById('knob');
  knob.style.width = `${active.offsetWidth}px`;
  knob.style.transform = `translateX(${active.offsetLeft}px)`;
}

export function setUp(reload) {
  for (const [id, value] of [['pMonth', 'month'], ['pYear', 'year']]) {
    document.getElementById(id).addEventListener('click', () => {
      period = value;
      document.getElementById('pMonth').setAttribute('aria-pressed', String(period === 'month'));
      document.getElementById('pYear').setAttribute('aria-pressed', String(period === 'year'));
      moveKnob();
      reload();
    });
  }
}

export async function load(month) {
  const body = document.getElementById('summaryBody');
  requestAnimationFrame(moveKnob);
  document.getElementById('pMonth').textContent = monthName(month).split(' ')[0];
  document.getElementById('pYear').textContent = `Year ${month.slice(0, 4)}`;
  try {
    body.innerHTML = period === 'month' ? monthHtml(await api.month(month)) : yearHtml(await api.year(month.slice(0, 4)));
    countAll(body);
  } catch (problem) {
    body.innerHTML = problemTile(problem.message);
  }
  requestAnimationFrame(moveKnob);
}
