"""Integration tests: the MCP tools against the Neon `test` branch."""

import asyncio
from contextlib import nullcontext
from datetime import date, timedelta

import psycopg
import pytest

from aperture import db
from aperture.models import BalanceSnapshot, BudgetSettings
from mcp_server import server


def call(tool: str, arguments: dict[str, object]) -> str:
    return str(asyncio.run(server.mcp.call_tool(tool, arguments)))


def test_added_purchase_is_saved_and_counted_today(
    conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server.db, "connect", lambda: nullcontext(conn))
    today = date.today()
    db.insert_balance(conn, BalanceSnapshot(today, 10_000))
    db.save_budget_settings(conn, BudgetSettings(0, 0, today + timedelta(days=10)))

    saved = call("add_transaction", {"type": "expense", "amount": 250, "category": "Bus"})
    report = call("today", {})

    assert "Saved #" in saved and "250  bus" in saved
    assert "Safe to spend today:  Rs 1,000" in report
    assert "Spent today:          Rs 250" in report
    assert [t.amount for t in db.list_transactions(conn, today, today)] == [250]
