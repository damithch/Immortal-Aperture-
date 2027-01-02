// Goals screen: every rank (money goal) from the database with its progress, and a "what if
// you saved more?" slider. The slider asks the Python forecast (wisdom.months_to_target), so
// the maths stays in one place.
import { api } from './api.js';
import { countAll, esc, problemTile, rs, short } from './ui.js';

const LOOKS = ['on-sky', 'on-tang', 'on-lime', 'on-lilac'];
const STATUS_TEXT = { ahead: 'Ahead', on_track: 'On track', behind: 'Behind' };
let timer = null;

const year = (iso) => iso.slice(0, 4);

function rankTile(rank, i) {
  const look = LOOKS[i % LOOKS.length];
  const progress = rank.current == null ? 0 : Math.max(0, Math.min(1, rank.current / rank.target));
  const status = rank.status ? `<span class="status">${STATUS_TEXT[rank.status]}</span>` : '';
  const current = rank.current == null
    ? 'Add a wallet to see your progress.'
    : `${rs(rank.current)} ${rank.is_balance ? 'so far' : `(${esc(rank.kind_text)})`}`;
  const needed = rank.needed_monthly != null
    ? `<p class="note">To reach it by ${year(rank.deadline)}, you'd need to save about ${rs(rank.needed_monthly)} a month.</p>` : '';
  return `<div class="tile ${look} s6 pop" style="animation-delay:${0.05 + i * 0.07}s">
    <div class="row between"><div class="lbl">Rank ${rank.rank} · ${esc(rank.name)} · by ${year(rank.deadline)}</div>${status}</div>
    <div class="big num mid" style="margin-top:6px">${short(rank.target)}</div>
    <div class="meter"><i style="width:${progress * 100}%"></i></div>
    <div class="row between" style="font-weight:700"><span class="num">${current}</span><span>${(progress * 100).toFixed(progress < 0.01 && progress > 0 ? 2 : 0)}%</span></div>
    ${needed}</div>`;
}

function ladderTile(ranks) {
  // All ranks as steps, lowest first; the ones you've reached are filled in.
  const steps = ranks.map((r) => {
    const done = r.current != null && r.current >= r.target;
    return `<div style="flex:1;display:flex;flex-direction:column;align-items:center;gap:6px">
      <div style="width:100%;height:${30 + (r.rank / ranks.length) * 90}px;border-radius:10px 10px 4px 4px;background:${done ? 'var(--dark)' : 'rgba(18,19,24,.10)'};transform-origin:bottom;animation:grow .9s var(--spring) both;animation-delay:${r.rank * 0.08}s"></div>
      <small class="lbl" style="font-size:11px;text-align:center">${r.rank}. ${esc(r.name)}</small></div>`;
  }).join('');
  return `<div class="tile s12 pop"><div class="row between"><h3 style="font-size:18px">The climb</h3><span class="lbl">Filled steps are ranks you've reached</span></div>
    <div class="row" style="align-items:flex-end;gap:8px;margin-top:18px;flex-wrap:nowrap">${steps}</div></div>`;
}

function sliderTile(goals, balanceRanks) {
  const start = Math.max(1000, goals.monthly_saving || 50000);
  const max = Math.max(200000, Math.ceil((start * 4) / 10000) * 10000, ...balanceRanks.map((r) => Math.ceil(((r.needed_monthly || 0) * 1.2) / 10000) * 10000));
  const options = balanceRanks.map((r) => `<option value="${r.rank}">Rank ${r.rank}: ${esc(r.name)} (${short(r.target)})</option>`).join('');
  const growth = goals.annual_return ? `${(goals.annual_return * 100).toFixed(1).replace(/\.0$/, '')}% growth a year` : 'no growth assumed';
  return `<div class="tile s12 pop">
    <div class="slider-head"><h3 style="font-size:18px">What if you saved more?</h3><select id="fcRank" aria-label="Goal">${options}</select></div>
    <label for="fcSave" class="lbl" style="display:block;margin-top:14px">Save each month: <b class="num" id="fcVal" style="color:var(--ink)">${rs(start)}</b> <span>(${growth})</span></label>
    <input type="range" id="fcSave" min="0" max="${max}" step="5000" value="${Math.round(start / 5000) * 5000}">
    <div class="kpis" style="margin-top:6px">
      <div><div class="lbl">You'd reach it in</div><div class="big num" style="font-size:40px" id="fcYears">…</div></div>
      <div><div class="lbl">Around</div><div class="big num" style="font-size:40px" id="fcWhen">…</div></div>
      <div><div class="lbl">Compared with your deadline</div><div class="big num" style="font-size:28px;margin-top:8px" id="fcVs">…</div></div>
    </div></div>`;
}

function showForecast(result) {
  const years = document.getElementById('fcYears'), when = document.getElementById('fcWhen'), vs = document.getElementById('fcVs');
  if (!years) return;
  if (result.message || result.months == null) {
    years.textContent = 'Never'; when.textContent = '—';
    vs.textContent = result.message || 'Save more than nothing to get there';
    return;
  }
  const y = result.months / 12;
  years.textContent = result.months < 12 ? `${result.months} month${result.months === 1 ? '' : 's'}` : `${y.toFixed(y < 10 ? 1 : 0)} years`;
  when.textContent = new Date(`${result.reach_month}-01T00:00:00`).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' });
  const late = result.months_late;
  vs.textContent = late > 0 ? `${late >= 12 ? `${Math.round(late / 12)} years` : `${late} months`} late`
    : late === 0 ? 'Right on time' : `${-late >= 12 ? `${Math.round(-late / 12)} years` : `${-late} months`} early`;
  vs.style.color = late > 0 ? '#B3261E' : '#138A5E';
}

function askForecast() {
  const saving = +document.getElementById('fcSave').value;
  const rank = +document.getElementById('fcRank').value;
  document.getElementById('fcVal').textContent = rs(saving);
  clearTimeout(timer);
  timer = setTimeout(async () => {
    try { showForecast(await api.forecast(saving, rank)); } catch (problem) { showForecast({ message: problem.message }); }
  }, 180); // wait until the slider settles, so dragging doesn't send dozens of requests
}

export async function load() {
  const body = document.getElementById('goalsBody');
  try {
    const goals = await api.goals();
    if (!goals.ranks.length) { body.innerHTML = problemTile('No ranks yet. Add your goals with add-rank, then they show up here.'); return; }
    const balanceRanks = goals.ranks.filter((r) => r.is_balance);
    body.innerHTML = goals.ranks.map(rankTile).join('') + (goals.ranks.length > 1 ? ladderTile(goals.ranks) : '')
      + (balanceRanks.length ? sliderTile(goals, balanceRanks) : '');
    countAll(body);
    if (balanceRanks.length) {
      document.getElementById('fcSave').addEventListener('input', askForecast);
      document.getElementById('fcRank').addEventListener('change', askForecast);
      askForecast();
    }
  } catch (problem) {
    body.innerHTML = problemTile(problem.message);
  }
}
