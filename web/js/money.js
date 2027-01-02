// Money in screen: own earnings vs money from parents, client projects, and the full cost of
// living (what you paid plus what your parents paid for you directly).
import { api } from './api.js';
import { BAR_COLOURS, countAll, monthName, problemTile, rs, title } from './ui.js';

const RADIUS = 66;
const CIRCLE = 2 * Math.PI * RADIUS;

function splitTile(m) {
  const own = m.own_income, parents = m.parents_gave;
  const ownShare = m.income ? Math.round((own / m.income) * 100) : 0;
  const words = m.income
    ? `${ownShare}% came from your own work.${parents ? ` Your parents gave ${rs(parents)}.` : ''}`
    : 'No money in yet this month.';
  const parts = [];
  if (own) parts.push(`<div style="flex:${own};background:var(--lime);color:var(--dark)">You earned ${rs(own)}</div>`);
  if (parents) parts.push(`<div style="flex:${parents};background:var(--sky);color:#06172E;animation-delay:.2s">Parents ${rs(parents)}</div>`);
  return `<div class="tile s12 pop" style="animation-delay:.05s">
    <div class="row between"><div><div class="lbl">Money in this month</div>
      <div class="big num mid" style="margin-top:4px"><span data-count="${m.income}">Rs 0</span></div></div>
      <div class="lbl" style="max-width:320px">${words}</div></div>
    ${parts.length ? `<div class="split">${parts.join('')}</div>` : ''}</div>`;
}

function projectsTile(projects) {
  const names = Object.keys(projects);
  const top = Math.max(1, ...Object.values(projects));
  const total = Object.values(projects).reduce((a, b) => a + b, 0);
  const bars = names.map((name, i) => `<div class="hb"><div class="row between"><b>${title(name)}</b><b class="num">${rs(projects[name])}</b></div>
    <div class="tr"><i style="width:${(projects[name] / top) * 100}%;background:${BAR_COLOURS[i % BAR_COLOURS.length]};animation-delay:${0.2 + i * 0.12}s"></i></div></div>`).join('');
  return `<div class="tile s7 pop" style="animation-delay:.12s">
    <div class="row between"><h3 style="font-size:18px">Client projects</h3><span class="lbl">Paid this month</span></div>
    <div class="bars">${names.length ? bars + `<div class="row between" style="border-top:1px solid var(--line);padding-top:14px"><span class="lbl">${names.length} project${names.length === 1 ? '' : 's'}</span><b class="num">${rs(total)}</b></div>`
      : '<p class="empty">No project income this month. Tag client income with a project to see it here.</p>'}</div></div>`;
}

function costTile(m) {
  const youShare = m.cost_of_living ? m.expenses / m.cost_of_living : 1;
  const paidRows = Object.entries(m.parents_paid_by_category)
    .map(([category, amount]) => `<div><span><i style="background:#4F9DFF"></i>${title(category)}, paid by parents</span><b class="num">${rs(amount)}</b></div>`).join('');
  return `<div class="tile s5 on-lime pop" style="animation-delay:.19s">
    <div class="lbl">Your real cost of living</div>
    <div class="big num" style="font-size:clamp(34px,4vw,48px);margin:4px 0 14px"><span data-count="${m.cost_of_living}">Rs 0</span></div>
    <div class="donut">
      <svg viewBox="0 0 180 180" role="img" aria-label="You paid ${Math.round(youShare * 100)} percent, your parents paid the rest directly">
        <circle cx="90" cy="90" r="${RADIUS}" fill="none" stroke="rgba(18,19,24,.12)" stroke-width="24"/>
        <circle class="seg2" id="dYou" cx="90" cy="90" r="${RADIUS}" fill="none" stroke="#121318" stroke-width="24" transform="rotate(-90 90 90)" stroke-dasharray="0 ${CIRCLE}"/>
        <circle class="seg2" id="dPar" cx="90" cy="90" r="${RADIUS}" fill="none" stroke="#4F9DFF" stroke-width="24" transform="rotate(${-90 + 360 * youShare} 90 90)" stroke-dasharray="0 ${CIRCLE}"/>
        <text x="90" y="86" text-anchor="middle" font-family="Unbounded" font-weight="800" font-size="26" fill="#121318">${Math.round(youShare * 100)}%</text>
        <text x="90" y="108" text-anchor="middle" font-size="12" fill="#3C4414">paid by you</text></svg>
      <div class="key"><div><span><i style="background:#121318"></i>You paid</span><b class="num">${rs(m.expenses)}</b></div>${paidRows}</div>
    </div>
    <p class="note" style="color:#3C4414">${m.parents_paid ? "What your parents pay directly never touches your wallets, but it's still part of what your life costs." : 'Everything this month came out of your own wallets.'}</p></div>`;
}

function animateDonut(m) {
  const youShare = m.cost_of_living ? m.expenses / m.cost_of_living : 1;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const gap = youShare > 0 && youShare < 1 ? 3 : 0;
    document.getElementById('dYou')?.setAttribute('stroke-dasharray', `${Math.max(0, CIRCLE * youShare - gap)} ${CIRCLE}`);
    document.getElementById('dPar')?.setAttribute('stroke-dasharray', `${Math.max(0, CIRCLE * (1 - youShare) - gap)} ${CIRCLE}`);
  }));
}

export async function load(month) {
  const body = document.getElementById('moneyBody');
  try {
    const m = await api.month(month);
    document.getElementById('moneySub').textContent = `${monthName(m.month)}. Your own earnings, your parents' help, and what your life really costs.`;
    if (!m.has_data) { body.innerHTML = problemTile(`Nothing logged in ${monthName(m.month)} yet.`); return; }
    body.innerHTML = splitTile(m) + projectsTile(m.projects) + costTile(m);
    countAll(body);
    animateDonut(m);
  } catch (problem) {
    body.innerHTML = problemTile(problem.message);
  }
}
