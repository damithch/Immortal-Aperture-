# 🐛 Immortal Aperture

> *Every Gu Master begins with an empty aperture.*  
> *What fills it is decided one primeval stone at a time.*

**Immortal Aperture** is a cultivation-themed personal finance tracker. Your money is your primeval essence, your goals are cultivation ranks, and every day you decide whether your aperture grows or withers.

It's written in Python, keeps its data in **Neon** (serverless Postgres), and exposes an **MCP server**, so you can log, check and plan your cultivation by talking to an AI assistant.

*Names and themes are inspired by the web novel* Reverend Insanity *by Gu Zhen Ren. This is an unofficial, non-commercial fan project.*

---

## The Gu

Each part of the system is a Gu you refine.

| Gu | Module | Power |
| --- | --- | --- |
| **Primeval Stone Gu** | `primeval` | Daily budget: how much you can safely spend today, what you've spent, and how many days your stones will last |
| **Ledger Gu** | `ledger` | Monthly record: income, expenses, savings and where your essence leaks |
| **Wisdom Gu** | `wisdom` | Deduction: projects your savings forward, shows how long a goal will take and what it demands each month |
| **Spring Autumn Cicada** | `cicada` | Rewind and try another path: compare what-if scenarios against your current road |

---

## Cultivation ranks

Goals are ranks. Each rank has a target, a deadline, and a status: **ahead**, **on track**, or **behind**.

| Rank | Example realm | Example target |
| --- | --- | --- |
| 1 | Awakening | Start tracking every expense |
| 2 | Steady flow | Reach a stable monthly income |
| 3 | Foundation | Build an emergency fund |
| 4 | Proof | Earn recurring side income |
| 5+ | Toward immortality | Your long-term net worth goal |

You define your own ranks. A Gu Master's path is their own.

### Three paths of essence

Net worth grows from three sources, each tracked on its own:

1. **Salary path**: income from a job
2. **Side path**: recurring income from clients or products
3. **Ownership path**: equity in something you build

---

## How it works

```
AI assistant ──► mcp_server/ ─┐
CLI (cli.py) ─────────────────┼──► aperture/ (pure logic) ──► aperture/db.py ──► Neon Postgres
(later) api/ + web/ ──────────┘
```

- All calculations live in plain, tested Python functions that never touch the database.
- Only `aperture/db.py` talks to Neon, using plain parameterized SQL (no ORM).
- The CLI, the MCP server, and later the API and dashboard, are thin wrappers around those functions.
- Neon branches act as environments: `main` for real data, `dev` for trying migrations, `test` for integration tests.

---

## Tech stack

- Python 3.12+
- Neon (serverless Postgres) via `psycopg` v3
- Plain numbered SQL migrations
- `python-dotenv` for configuration
- FastMCP (Model Context Protocol)
- pytest, ruff, GitHub Actions
- Planned: NumPy (Monte Carlo forecasts), FastAPI, Next.js dashboard

---

## Getting started

```bash
git clone https://github.com/<your-username>/immortal-aperture.git
cd immortal-aperture
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env                 # then set DATABASE_URL to your Neon connection string
python -m aperture.migrate           # create the tables
python scripts/seed_demo.py          # optional: fake demo data (never on the main branch)
python -m aperture.cli today         # see today's safe-to-spend
python -m aperture.cli log-forecast  # once a month: predict this month, fill in last month
pytest tests/unit                    # run the unit tests (no database needed)
```

You'll need a free [Neon](https://neon.tech) project. Use the pooled connection string with `sslmode=require`.

### Connect to an AI assistant (MCP)

In Claude Desktop, open **Settings → Developer → Edit Config**, add this with your own path, then quit and reopen Claude Desktop:

```json
{
  "mcpServers": {
    "immortal-aperture": {
      "command": "C:/path/to/immortal-aperture/.venv/Scripts/python.exe",
      "args": ["-m", "mcp_server.server"]
    }
  }
}
```

On macOS or Linux, use `/path/to/immortal-aperture/.venv/bin/python`. The server uses the `DATABASE_URL` in your `.env`.

All the tools below work now.

### Host it on Vercel (use it from anywhere)

`mcp_server/remote.py` serves the same tools over HTTP at `/mcp`, so a hosted assistant (like a Claude custom connector) can reach them. Vercel runs it as one Python function; `pyproject.toml` (`[tool.vercel]`) points Vercel at it.

1. Import this repo as a new project in Vercel (no framework preset, no build command).
2. In **Project → Settings → Environment Variables**, add:
   - `DATABASE_URL`: your Neon **pooled** connection string with `sslmode=require`.
   - `APERTURE_API_TOKEN`: a long random secret (at least 32 characters), e.g. from `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
   - `APERTURE_TIMEZONE`: your time zone, so "today" is your day and not UTC's. For Sri Lanka use `<+0530>-5:30` (the POSIX form of UTC+05:30).
3. Deploy, then open `https://<your-project>.vercel.app/`. It should answer `{"status": "ok"}`.
4. Connect an assistant to `https://<your-project>.vercel.app/mcp`:
   - If it can send headers, use `Authorization: Bearer <APERTURE_API_TOKEN>`.
   - If it can't (Claude custom connectors ask only for a URL), use `https://<your-project>.vercel.app/mcp?key=<APERTURE_API_TOKEN>`. That URL works like a password and shows in Vercel's request logs, so keep it private and change the token if it leaks.

Without `APERTURE_API_TOKEN`, `/mcp` refuses every request. Run it locally with `uvicorn mcp_server.remote:app --port 8000`.

---

## MCP tools

| Tool | What it does |
| --- | --- |
| `add_transaction` | Log income or an expense |
| `today` | Safe-to-spend today and what you've spent |
| `cost_to_goal` | How many days a purchase delays a rank |
| `monthly_summary` | Income, expenses, savings for a month |
| `rank_status` | Progress on every rank |
| `compare_scenarios` | What-if comparisons (Spring Autumn Cicada) |

---

## Roadmap

- [ ] Primeval: daily budget + CLI
- [ ] MCP server v1
- [ ] Ledger: monthly summaries
- [ ] Wisdom: forecasts + ranks
- [ ] Spring Autumn Cicada: scenarios
- [ ] Forecast log: compare predictions with reality
- [ ] Monte Carlo odds for each rank
- [ ] Web dashboard

---

## Privacy

Your financial data lives only in your own private Neon database, never in this repository. If you connect an AI assistant, what you type to it and what the tools return are also sent to that assistant's provider. Your connection string stays in `.env`, which is git-ignored, as is your private `PLAN.md`. Screenshots, tests and demos use generated sample data only.

---

## Disclaimer

This is a personal learning project, not financial advice. *Reverend Insanity* and its characters belong to their author. This project is not affiliated with or endorsed by them.

---

> *The road is long and the heavens are indifferent.*  
> *Cultivate anyway.*
