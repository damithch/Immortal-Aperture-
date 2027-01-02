// The "Something else" form: any income or spending, with wallet, parents and project tags.
import { api } from './api.js';
import { esc, title, toast } from './ui.js';

const dialog = () => document.getElementById('addDialog');
let onSaved = null;
let type = 'expense';

function setType(next) {
  type = next;
  const form = document.getElementById('addForm');
  form.querySelectorAll('[data-type]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.type === type)));
  form.querySelector('[data-income-only]').hidden = type !== 'income';
  document.getElementById('parentsText').textContent = type === 'income' ? 'Money from my parents' : 'Paid by my parents (not from my wallets)';
}

export function openAddForm(today, callback) {
  onSaved = callback;
  const form = document.getElementById('addForm');
  form.reset();
  setType('expense');
  form.elements.date.value = today.date;
  form.elements.wallet.innerHTML = today.wallets.length
    ? today.wallets.map((w, i) => `<option value="${esc(w)}"${i === 0 ? ' selected' : ''}>${title(w)}</option>`).join('')
    : '<option value="">No wallets yet</option>';
  document.getElementById('categoryList').innerHTML = today.quick.map((q) => `<option value="${esc(q.category)}">`).join('');
  document.getElementById('addError').textContent = '';
  dialog().showModal();
  form.elements.amount.focus();
}

export function setUpAddForm() {
  const form = document.getElementById('addForm');
  form.querySelectorAll('[data-type]').forEach((b) => b.addEventListener('click', () => setType(b.dataset.type)));
  document.getElementById('addClose').addEventListener('click', () => dialog().close());
  form.elements.from_parents.addEventListener('change', () => {
    form.elements.wallet.disabled = type === 'expense' && form.elements.from_parents.checked; // parents paid: no wallet
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submit = document.getElementById('addSubmit');
    const parentsPaid = type === 'expense' && form.elements.from_parents.checked;
    const entry = {
      type,
      amount: Number(form.elements.amount.value),
      category: form.elements.category.value,
      date: form.elements.date.value || undefined,
      from_parents: form.elements.from_parents.checked,
      wallet: parentsPaid ? undefined : (form.elements.wallet.value || undefined),
      project: type === 'income' ? (form.elements.project.value || undefined) : undefined,
      note: form.elements.note.value || undefined,
    };
    submit.disabled = true;
    try {
      const saved = await api.addTransaction(entry);
      dialog().close();
      toast(`Saved ${saved.category}`);
      if (onSaved) onSaved(saved);
    } catch (problem) {
      document.getElementById('addError').textContent = problem.message;
    } finally {
      submit.disabled = false;
    }
  });
}
