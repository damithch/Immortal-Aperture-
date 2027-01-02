// Wallets screen: a fanned stack of wallet cards, and "move money" between two wallets with
// a little shower of coins.
import { api } from './api.js';
import { countAll, esc, fmt, niceDate, problemTile, reduceMotion, rs, svg, title, toast, tween } from './ui.js';

const CARD_COLOURS = [['#4F9DFF', '#06172E'], ['#CDF24B', '#121318'], ['#FF6B3D', '#1E0A03'], ['#E7E0FF', '#1C1230'], ['#34D399', '#052E1F']];
const KIND_TEXT = { cash: 'In your pocket', bank: 'Bank account', card: 'Card', other: 'Other' };
const AMOUNTS = [1000, 2500, 5000, 10000, 20000];

let wallets = [];
let order = [];
let from = 0;
let to = 1;
let amount = 5000;

const cardHtml = (w, i) => {
  const [bg, fg] = CARD_COLOURS[i % CARD_COLOURS.length];
  return `<button class="card" type="button" data-w="${i}" style="background:${bg};color:${fg}">
    <span class="nm"><span>${title(w.name)}${w.is_default ? ' ★' : ''}</span><span style="opacity:.7">${KIND_TEXT[w.kind] || ''}</span></span>
    <span class="chip"></span>
    <span><span style="font-size:13px;font-weight:700;opacity:.75;display:block">Balance</span><b class="num" id="bal${i}">${rs(w.balance)}</b></span></button>`;
};

const transferHtml = (t, isNew = false) => `<div class="item${isNew ? ' new' : ''}"><span class="ico">${svg('swap')}</span>
  <span class="t"><b>${title(t.from)} to ${title(t.to)}</b><span>${isNew ? 'Just now' : niceDate(t.date)}${t.note ? ' · ' + esc(t.note) : ''}</span></span><span class="a num">${rs(t.amount)}</span></div>`;

function layout() {
  const stack = document.getElementById('stack');
  order.forEach((wi, pos) => {
    const card = stack.querySelector(`[data-w="${wi}"]`);
    card.style.transform = `translateY(${pos * -18}px) translateZ(${-pos * 60}px) rotateX(${pos * 6}deg) rotateZ(${pos === 0 ? 0 : (pos % 2 ? -4 : 4)}deg) scale(${1 - pos * 0.06})`;
    card.style.zIndex = String(10 - pos);
    card.style.filter = pos ? 'brightness(.92)' : 'none';
    card.setAttribute('aria-label', `${wallets[wi].name}, balance ${rs(wallets[wi].balance)}${pos ? '. Bring to front' : ''}`);
  });
}

function syncMove() {
  document.getElementById('fromName').textContent = wallets[from].name;
  document.getElementById('toName').textContent = wallets[to].name;
  document.getElementById('moveBtn').textContent = `Move ${rs(amount)} from ${wallets[from].name} to ${wallets[to].name}`;
}

const next = (current, other) => {
  let n = (current + 1) % wallets.length;
  if (n === other) n = (n + 1) % wallets.length;
  return n;
};

function coins(fromCard, stack) {
  const a = fromCard.getBoundingClientRect();
  const b = stack.getBoundingClientRect();
  for (let k = 0; k < 5; k += 1) {
    const coin = document.createElement('div');
    coin.className = 'coin';
    document.body.appendChild(coin);
    const sx = a.left + a.width * 0.3 + k * 8, sy = a.top + 40, ex = b.left + b.width * 0.5, ey = b.top + 140;
    coin.animate([
      { transform: `translate(${sx}px,${sy}px) scale(.6)`, opacity: 0 },
      { transform: `translate(${(sx + ex) / 2}px,${Math.min(sy, ey) - 120}px) scale(1.1)`, opacity: 1, offset: 0.5 },
      { transform: `translate(${ex}px,${ey}px) scale(.5)`, opacity: 0 },
    ], { duration: 800, delay: k * 70, easing: 'cubic-bezier(.3,.6,.3,1)', fill: 'both' }).onfinish = () => coin.remove();
  }
}

async function move() {
  const button = document.getElementById('moveBtn');
  const source = wallets[from], target = wallets[to];
  button.disabled = true;
  try {
    await api.transfer({ from: source.name, to: target.name, amount });
    const stack = document.getElementById('stack');
    if (!reduceMotion.matches) coins(stack.querySelector(`[data-w="${from}"]`), stack);
    const oldFrom = source.balance, oldTo = target.balance;
    source.balance -= amount;
    target.balance += amount;
    setTimeout(() => {
      tween(document.getElementById(`bal${from}`), oldFrom, source.balance, 'Rs ');
      tween(document.getElementById(`bal${to}`), oldTo, target.balance, 'Rs ');
      const list = document.getElementById('transfers');
      list.querySelector('.empty')?.remove();
      list.insertAdjacentHTML('afterbegin', transferHtml({ from: source.name, to: target.name, amount }, true));
      order = [to, ...order.filter((x) => x !== to)];
      layout();
    }, reduceMotion.matches ? 0 : 650);
    toast(`Moved ${rs(amount)} to ${target.name}`);
  } catch (problem) {
    toast(problem.message);
  } finally {
    button.disabled = false;
  }
}

function draw(data) {
  const body = document.getElementById('walletsBody');
  wallets = data.wallets;
  if (!wallets.length) {
    body.innerHTML = problemTile('No wallets yet. Add one with add-wallet (for example cash and bank), then they show up here.');
    return;
  }
  order = wallets.map((_, i) => i);
  from = wallets.length > 1 ? 1 : 0;
  to = 0;
  const canMove = wallets.length > 1;
  body.innerHTML = `
    <div class="tile s6 pop" style="animation-delay:.05s">
      <div class="lbl">Total across wallets</div>
      <div class="big num" style="font-size:clamp(36px,4.6vw,56px);margin-top:6px"><span data-count="${data.total}">Rs 0</span></div>
      <div class="stack" id="stack">${wallets.map(cardHtml).join('')}</div>
    </div>
    <div class="tile s6 pop" style="animation-delay:.12s">
      <h3 style="font-size:18px;margin-bottom:14px">Move money</h3>
      ${canMove ? `<div class="flow">
        <button class="sel" id="fromBtn" type="button"><span>From</span><b id="fromName"></b></button>
        <button class="arrow" id="swap" type="button" aria-label="Swap from and to">${svg('arrow', '#fff')}</button>
        <button class="sel" id="toBtn" type="button"><span>To</span><b id="toName"></b></button></div>
      <div class="amts" id="amts">${AMOUNTS.map((a) => `<button class="amt num" type="button" aria-pressed="${a === amount}" data-a="${a}">Rs ${fmt(a)}</button>`).join('')}</div>
      <button class="go" id="moveBtn" type="button"></button>` : '<p class="empty">Add a second wallet to move money between them.</p>'}
      <div class="list" id="transfers" style="margin-top:16px">${data.transfers.length ? data.transfers.map((t) => transferHtml(t)).join('') : '<p class="empty">No transfers in the last two months.</p>'}</div>
    </div>`;
  countAll(body);
  body.querySelectorAll('.card').forEach((card) => card.addEventListener('click', () => {
    const wi = +card.dataset.w;
    order = [wi, ...order.filter((x) => x !== wi)];
    layout();
  }));
  layout();
  if (!canMove) return;
  body.querySelectorAll('.amt').forEach((b) => b.addEventListener('click', () => {
    amount = +b.dataset.a;
    body.querySelectorAll('.amt').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    syncMove();
  }));
  document.getElementById('fromBtn').addEventListener('click', () => { from = next(from, to); syncMove(); });
  document.getElementById('toBtn').addEventListener('click', () => { to = next(to, from); syncMove(); });
  document.getElementById('swap').addEventListener('click', () => { [from, to] = [to, from]; syncMove(); });
  document.getElementById('moveBtn').addEventListener('click', move);
  syncMove();
}

export async function load() {
  try {
    draw(await api.wallets());
  } catch (problem) {
    document.getElementById('walletsBody').innerHTML = problemTile(problem.message);
  }
}
