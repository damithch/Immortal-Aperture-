"""Unit tests for the MCP tools: what they offer and what they refuse (no database)."""

import asyncio
from typing import Any

import psycopg
import pytest
from mcp.server.fastmcp.exceptions import ToolError

from mcp_server import server


@pytest.fixture(autouse=True)
def no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail like an unreachable database if a test gets as far as connecting."""

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise psycopg.OperationalError("could not reach secret-host as secret-user")

    monkeypatch.setattr(server.db, "connect", refuse)


def call(tool: str, arguments: dict[str, Any]) -> Any:
    return asyncio.run(server.mcp.call_tool(tool, arguments))


def test_offers_only_the_eleven_tools() -> None:
    tools = asyncio.run(server.mcp.list_tools())

    assert {tool.name for tool in tools} == {
        "add_transaction",
        "today",
        "monthly_summary",
        "rank_status",
        "cost_to_goal",
        "compare_scenarios",
        "add_wallet",
        "transfer_money",
        "wallet_balances",
        "year_summary",
        "project_income",
    }
    assert all(tool.description for tool in tools)


@pytest.mark.parametrize(
    "bad",
    [
        {"amount": 0},
        {"amount": -5},
        {"amount": 10.5},
        {"type": "gift"},
        {"category": "  "},
        {"date": "2026-13-01"},
        {"engine": "salary"},
    ],
)
def test_bad_input_is_refused_before_connecting(bad: dict[str, Any]) -> None:
    good = {"type": "expense", "amount": 250, "category": "bus"}

    with pytest.raises(ToolError) as error:
        call("add_transaction", {**good, **bad})
    assert "database request failed" not in str(error.value)


def test_database_errors_hide_connection_details(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(ToolError, match="database request failed") as error:
        call("today", {})

    output = capsys.readouterr()
    assert "secret" not in str(error.value) + output.out + output.err
    assert output.out == ""


@pytest.mark.parametrize("bad", ["December", "2026-13", "2026/12", ""])
def test_bad_month_is_refused_before_connecting(bad: str) -> None:
    with pytest.raises(ToolError, match="YYYY-MM"):
        call("monthly_summary", {"month": bad})


@pytest.mark.parametrize("bad", [{"amount": 0}, {"amount": -100}, {"amount": 9.5}, {"rank": "one"}])
def test_bad_cost_to_goal_input_is_refused_before_connecting(bad: dict[str, Any]) -> None:
    with pytest.raises(ToolError) as error:
        call("cost_to_goal", {"amount": 5_000, **bad})
    assert "database request failed" not in str(error.value)


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"baseline": {}},
        {"raise": {"salary": 5}},
        {"raise": {"income_change": 10.5}},
        {"cut": {"expense_cut_pct": 1.5}},
        {"cut": {"category": "food"}},
        {"later": {"income_change": 5, "from_month": 0}},
    ],
)
def test_bad_scenarios_are_refused_before_connecting(bad: dict[str, Any]) -> None:
    with pytest.raises(ToolError) as error:
        call("compare_scenarios", {"scenarios": bad})
    assert "database request failed" not in str(error.value)


@pytest.mark.parametrize("bad", [{"months": 0}, {"months": 601}, {"target": 0}])
def test_bad_scenario_options_are_refused_before_connecting(bad: dict[str, Any]) -> None:
    scenarios = {"raise": {"income_change": 5_000}}

    with pytest.raises(ToolError) as error:
        call("compare_scenarios", {"scenarios": scenarios, **bad})
    assert "database request failed" not in str(error.value)
