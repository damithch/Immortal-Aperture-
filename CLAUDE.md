# CLAUDE.md: Immortal Aperture

Implementation guide for Claude Code. Read this fully before writing any code.

Immortal Aperture is a cultivation-themed personal finance tracker: a daily budget, monthly summaries, forecasts and scenarios, exposed through an MCP server. Data lives in **Neon** (serverless Postgres).

- `README.md` is the public description. Keep it free of personal data.
- `PLAN.md` (git-ignored, local only) holds the owner's real goals and ranks. Read it for context. **Never copy its contents into committed files, commit messages, tests or seed data.**

---

## 1. How to work with the owner (guided mode)

The owner is building this to **learn**. He makes the decisions and understands every milestone, without reading every line.

1. **One milestone at a time** (section 8). Never start the next one until he says go.
2. **Before coding**, explain in 3–5 plain sentences what you'll build, how it works, and any decision he needs to make (give options plus your recommendation).
3. **After coding**, report:
   - what changed and in which files,
   - the **1–2 key functions** to read, with a 2-line explanation each,
   - the exact commands to run it and the tests, and the expected output.
4. **Then ask him to explain the key function back in his own words.** Correct him gently if he's off.
5. **Teach as you go.** Explain new concepts in one line (connection pooling, migrations, PMT, MCP tools).
6. **Keep it simple.** Plain functions, type hints, docstrings. No ORMs, no extra frameworks, no features not listed here.
7. **Ask, don't assume.** If something is unclear or looks wrong, stop and ask.
8. **Never run destructive database commands** (DROP, TRUNCATE, deleting Neon branches) without his explicit OK.

---

## 2. Architecture

```
AI assistant ──► mcp_server/ ─┐
CLI (cli.py) ─────────────────┼──► aperture/ (pure logic) ──► aperture/db.py ──► Neon Postgres
api/ + web/ (dashboard) ───────┘
```

**Golden rule:** calculations live only in pure functions in `aperture/` (`primeval.py`, `ledger.py`, `wisdom.py`, `cicada.py`, `wallets.py`). They take plain values or dataclasses and **never touch the database**. Only `aperture/db.py` talks to Neon. The CLI, MCP server and API are thin wrappers that load data, call the pure functions, and return results.

This keeps the logic testable without a database and in one place.

---

## 3. Tech stack

| Concern | Choice |
|---|---|
| Language | Python 3.12+ |
| Database | **Neon** Postgres |
| DB driver | `psycopg[binary]` v3 (plain SQL, no ORM) |
| Config | `python-dotenv`, `DATABASE_URL` in `.env` |
| Migrations | Plain numbered `.sql` files + a tiny runner (`aperture/migrate.py`) |
| MCP | `mcp[cli]` (FastMCP) |
| CLI | `argparse` (stdlib) |
| Tests | `pytest` |
| Lint/format | `ruff` |
| CI | GitHub Actions |
| Later | NumPy, FastAPI, Next.js |

---

## 4. Project structure

```
immortal-aperture/
├── CLAUDE.md
├── README.md               # public
├── PLAN.md                 # private, git-ignored
├── pyproject.toml
├── .env.example            # DATABASE_URL=postgresql://user:pass@host/db?sslmode=require
├── .gitignore              # .env, PLAN.md, .venv/, __pycache__/
├── .github/workflows/ci.yml
├── migrations/
│   ├── 001_init.sql
│   └── ...
├── aperture/
│   ├── __init__.py
│   ├── config.py           # loads DATABASE_URL
│   ├── db.py               # all SQL lives here
│   ├── migrate.py          # applies migrations in order
│   ├── models.py           # dataclasses
│   ├── primeval.py         # daily budget (pure)
│   ├── ledger.py           # monthly summary (pure)
│   ├── wisdom.py           # forecasts + ranks (pure)
│   ├── wallets.py          # wallet balances (pure)
│   ├── cicada.py           # scenarios (pure)
│   ├── reports.py          # loads data + pure functions -> text (CLI, MCP)
│   ├── dashboard.py        # loads data + pure functions -> dicts (web dashboard)
│   └── cli.py
├── api/
│   ├── auth.py             # token check + signed sign-in cookie
│   └── web.py              # /api/* JSON endpoints + serves web/
├── web/                    # dashboard: index.html, styles.css, js/ (no build step)
├── mcp_server/
│   ├── server.py           # stdio MCP
│   └── remote.py           # HTTP app for Vercel: /mcp + dashboard
├── scripts/
│   └── seed_demo.py        # fake data only
└── tests/
    ├── unit/               # pure functions, no DB
    │   ├── test_primeval.py
    │   ├── test_ledger.py
    │   ├── test_wisdom.py
    │   └── test_cicada.py
    └── integration/        # db.py against a Neon test branch
        └── test_db.py
```

---

## 5. Neon setup

Use **Neon branches** as environments. A branch is an instant copy-on-write copy of the database.

| Branch | Purpose | Env var |
|---|---|---|
| `main` | Real data, used daily | `DATABASE_URL` |
| `dev` | Trying migrations safely | `DATABASE_URL` (when developing) |
| `test` | Integration tests; can be reset anytime | `TEST_DATABASE_URL` |

Rules:
- Always connect with `sslmode=require`. Use the **pooled** connection string for the MCP server and the CLI.
- Never hard-code a connection string. Read it from `.env` via `config.py`, and fail with a clear message if it's missing.
- Test every new migration on `dev` before `main`.
- Integration tests run only when `TEST_DATABASE_URL` is set, and must never point at `main`. Add a guard that refuses to run if the URL host or branch looks like `main`.
- Neon free-tier computes auto-suspend, so the first query after idle may take a second or two. That's normal, so don't add retries for it.

---

## 6. Database schema (`migrations/001_init.sql`)

Money is always **whole rupees as `BIGINT`**. Never use float or numeric for amounts.

```sql
CREATE TABLE IF NOT EXISTS schema_migrations (
  version     TEXT PRIMARY KEY,
  applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE transactions (
  id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  date        DATE        NOT NULL,
  amount      BIGINT      NOT NULL CHECK (amount > 0),
  type        TEXT        NOT NULL CHECK (type IN ('income', 'expense')),
  category    TEXT        NOT NULL,
  kind        TEXT        CHECK (kind IN ('fixed', 'variable')),
  engine      TEXT        CHECK (engine IN ('salary', 'side', 'ownership')),
  note        TEXT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (type = 'income' OR engine IS NULL)
);
CREATE INDEX idx_transactions_date ON transactions (date);

CREATE TABLE budget_settings (
  id                INT    PRIMARY KEY CHECK (id = 1),
  monthly_income    BIGINT NOT NULL,
  savings_target    BIGINT NOT NULL,
  next_income_date  DATE   NOT NULL
);

CREATE TABLE fixed_bills (
  id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name     TEXT   NOT NULL,
  amount   BIGINT NOT NULL CHECK (amount > 0),
  due_day  INT    NOT NULL CHECK (due_day BETWEEN 1 AND 31),
  active   BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE balance_snapshots (
  id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  date    DATE   NOT NULL,
  amount  BIGINT NOT NULL
);

CREATE TABLE ranks (
  rank      INT    PRIMARY KEY,
  name      TEXT   NOT NULL,
  target    BIGINT NOT NULL,
  deadline  DATE   NOT NULL,
  kind      TEXT   NOT NULL CHECK (kind IN ('net_worth', 'fund', 'recurring_revenue', 'salary'))
);

CREATE TABLE assumptions (
  key    TEXT PRIMARY KEY,   -- income_growth, expense_growth, annual_return, inflation
  value  DOUBLE PRECISION NOT NULL
);

CREATE TABLE forecast_log (
  id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  made_on           DATE   NOT NULL,
  for_month         DATE   NOT NULL,   -- first day of the month
  predicted_saving  BIGINT NOT NULL,
  actual_saving     BIGINT
);
```

### Migration runner (`aperture/migrate.py`)
- Read `migrations/*.sql` in filename order.
- Skip versions already listed in `schema_migrations`.
- Apply each file plus its `schema_migrations` row **in one transaction**, so a failed migration leaves nothing half-applied.
- Never edit an applied migration. Add a new numbered file instead.

### `aperture/db.py` rules
- Parameterized queries only (`%s` placeholders). **Never** build SQL with f-strings.
- One function per query, returning dataclasses from `models.py`, e.g. `insert_transaction`, `list_transactions(start, end)`, `get_budget_settings`, `latest_balance`, `bills_due_between(start, end)`.
- Use `with psycopg.connect(...) as conn:` so connections close and transactions commit or roll back automatically.

---

## 7. Core functions and hand-checked tests

Every function below gets unit tests in `tests/unit/`, including these exact cases. They run **without** a database.

### `primeval.py`: daily budget
```python
def safe_to_spend_today(balance: int, bills_due: int, savings_target: int, days_until_income: int) -> int:
    """(balance - bills_due - savings_target) // days_until_income, never below 0."""
def spent_today(transactions: list[Transaction], day: date) -> int: ...
def runway_days(balance: int, avg_daily_spend: int) -> int: ...
```
- `safe_to_spend_today(30_000, 15_000, 5_000, 10)` → `1_000`
- `safe_to_spend_today(10_000, 15_000, 0, 5)` → `0`
- `days_until_income <= 0` → `ValueError`
- `runway_days(30_000, 1_500)` → `20`; `avg_daily_spend = 0` → a clear "no spending yet" result, never a crash

### `ledger.py`: monthly summary
```python
def monthly_summary(transactions: list[Transaction], month: date) -> MonthlySummary:
    """income, expenses, savings = income - expenses, savings_rate = savings / income (0.0 if no income)."""
def category_totals(transactions: list[Transaction], month: date) -> dict[str, int]: ...
```
- income 175,000 and expenses 115,000 → savings `60_000`, savings_rate ≈ `0.343`
- No income → savings_rate `0.0`, no division error

### `wisdom.py`: forecast and ranks
```python
def project_balance(start: int, monthly_saving: int, months: int, annual_return: float = 0.0) -> list[int]:
    """Each month: balance = balance * (1 + r/12) + monthly_saving. Round to whole rupees."""
def months_to_target(start: int, monthly_saving: int, target: int, annual_return: float = 0.0) -> int | None:
    """None if the target is unreachable (saving <= 0 and no growth)."""
def required_monthly_saving(start: int, target: int, months: int, annual_return: float) -> int:
    """PMT = (T - B(1+i)^n) * i / ((1+i)^n - 1), i = annual_return / 12; if i == 0: (T - B) / n."""
def required_growth_rate(current: int, target: int, months: int) -> float:
    """(target / current) ** (1 / months) - 1"""
def rank_status(rank: Rank, current_value: int, start_value: int, start_date: date, today: date) -> str:
    """Compare actual progress with linear expected progress: 'ahead' (>110%), 'on_track' (90–110%), 'behind'."""
```
- `project_balance(0, 60_000, 12)[-1]` → `720_000`
- `months_to_target(0, 60_000, 1_000_000)` → `17`
- `months_to_target(0, 0, 1_000_000)` → `None`
- `required_monthly_saving(0, 1_200_000, 12, 0.0)` → `100_000`
- `required_growth_rate(1_000, 2_000, 1)` → `1.0`

### `cicada.py`: scenarios
```python
def run_scenario(baseline: ScenarioInput, overrides: dict, months: int) -> list[int]:
    """Same forecast with overrides applied, e.g.
    {'income_change': 50_000, 'from_month': 6} or {'expense_cut_pct': 0.2, 'category': 'food'}."""
def compare_scenarios(baseline: ScenarioInput, scenarios: dict[str, dict], target: int, months: int) -> list[dict]:
    """Per scenario: final balance, months to target."""
```
- Empty overrides → identical to the baseline projection
- A positive income change → reaches the target no later than the baseline

---

## 8. Build order (milestones)

Each milestone ends with: tests pass, ruff is clean, the owner runs it himself, and he explains the key function back.

1. **Setup.** `pyproject.toml`, ruff, pytest, `.gitignore`, `.env.example`, `config.py`, CI running ruff plus unit tests. *Check:* `pytest` runs (0 tests is fine) and CI is green.
2. **Neon + migrations.** Create the `dev` and `test` branches (the owner does this in the Neon console, or you guide him), `001_init.sql`, `migrate.py`. *Check:* `python -m aperture.migrate` creates the tables, and running it twice does nothing the second time.
3. **Transactions.** `models.py`, `db.insert_transaction`, `db.list_transactions`, CLI `add` and `list`. Integration test on the `test` branch. *Check:* adding a transaction from the CLI shows up in `list`.
4. **Primeval.** Pure functions plus unit tests, `db` helpers for settings, bills and balance, CLI `today` and `set-balance`. *Check:* `today` prints safe-to-spend, spent today and runway. **The owner starts using it daily from here.**
5. **MCP v1.** `mcp_server/server.py` with `add_transaction` and `today`. Document the client config in the README. *Check:* the owner logs a purchase by chatting with the assistant.
6. **Ledger.** Monthly summary and category totals, CLI `month`, MCP `monthly_summary`.
7. **Wisdom.** Forecast functions, the ranks table, CLI `ranks`, MCP `rank_status` and `cost_to_goal` (how many days a purchase delays a rank).
8. **Cicada.** Scenarios, MCP `compare_scenarios`.
9. **Forecast log.** A monthly job that stores a prediction and later fills in the actual.
10. **Later (only when asked):** Monte Carlo odds (NumPy), FastAPI, a Next.js dashboard, insights from the owner's journal.

---

## 9. MCP server rules (`mcp_server/server.py`)

- Every tool is a thin wrapper: validate input → load from `db` → call a pure function → return a short, clear result.
- Tool docstrings describe the parameters in plain language, because the assistant reads them.
- Amounts in tool inputs and outputs are whole rupees.
- Write tools (`add_transaction`) return what was saved so the assistant can confirm it.
- No tool deletes or edits past transactions in v1.
- Don't log full transaction details to stdout. MCP stdio uses stdout for the protocol, so log to stderr.

| Tool | Calls |
|---|---|
| `add_transaction` | `db.insert_transaction` |
| `today` | `primeval.safe_to_spend_today`, `spent_today`, `runway_days` |
| `monthly_summary` | `ledger.monthly_summary` |
| `rank_status` | `wisdom.rank_status` |
| `cost_to_goal` | `wisdom.months_to_target` |
| `compare_scenarios` | `cicada.compare_scenarios` |

---

## 10. Commands

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

python -m aperture.migrate             # apply migrations
python -m aperture.cli add expense 1500 food --note "lunch"
python -m aperture.cli list --month 2026-12
python -m aperture.cli today
python -m mcp_server.server            # run the MCP server (stdio)

pytest tests/unit                      # fast, no DB
pytest tests/integration               # needs TEST_DATABASE_URL
ruff check . && ruff format .
```

---

## 11. Privacy and security

- `.env` and `PLAN.md` are git-ignored. Check `git status` before every commit.
- Never put real amounts, real goals or connection strings in code, tests, seed data, commits or the README.
- `scripts/seed_demo.py` generates **fake** data only, and refuses to run against the `main` branch.
- Before the repo goes public, check the git history for any leaked `.env`: `git log --all -- .env`.

---

## 12. Commits

- One small commit per step, with a clear message (for example `feat(primeval): add safe_to_spend_today`).
- Never commit failing tests or ruff errors.
- Ask before pushing.
