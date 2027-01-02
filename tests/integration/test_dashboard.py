"""Integration tests: the numbers the web dashboard shows, against the database."""

from datetime import date

import psycopg

from aperture import dashboard, db
from aperture.models import BudgetSettings, Rank, Transaction, Transfer, Wallet
from aperture.reports import add_wallet, save_transaction, transfer

OPENED = date(2001, 5, 1)
TODAY = date(2001, 5, 10)


def setup(conn: psycopg.Connection) -> None:
    add_wallet(conn, Wallet("bank", "bank", 50_000, OPENED))
    add_wallet(conn, Wallet("cash", "cash", 5_000, OPENED))
    db.save_budget_settings(conn, BudgetSettings(100_000, 5_000, date(2001, 5, 20)))


def test_today_data(conn: psycopg.Connection) -> None:
    setup(conn)
    save_transaction(conn, Transaction(date(2001, 5, 8), 300, "expense", "tea", wallet="cash"))
    save_transaction(conn, Transaction(TODAY, 500, "expense", "food", wallet="cash"))
    save_transaction(conn, Transaction(TODAY, 20_000, "expense", "boarding", from_parents=True))

    data = dashboard.today_data(conn, TODAY)

    assert data["budget"]["safe_to_spend"] == 4_970  # (54,700 - 5,000) // 10 days
    assert data["budget"]["spent"] == 500
    assert data["budget"]["left"] == 4_470
    assert data["budget"]["days_until_income"] == 10
    assert [e["category"] for e in data["entries"]] == ["boarding", "food"]  # newest first
    assert [d["spent"] for d in data["week"]] == [0, 0, 0, 0, 300, 0, 500]
    assert {q["category"] for q in data["quick"]} == {"tea", "food"}  # parents' payment left out
    assert data["wallets"] == ["bank", "cash"]


def test_today_data_without_a_budget_says_why(conn: psycopg.Connection) -> None:
    data = dashboard.today_data(conn, TODAY)

    assert data["budget"] is None
    assert data["message"].startswith("No balance yet")


def test_wallets_data(conn: psycopg.Connection) -> None:
    setup(conn)
    transfer(conn, Transfer(TODAY, "bank", "cash", 10_000))
    save_transaction(conn, Transaction(TODAY, 1_000, "expense", "food", wallet="cash"))

    data = dashboard.wallets_data(conn, TODAY)

    assert [(w["name"], w["balance"]) for w in data["wallets"]] == [
        ("bank", 40_000),
        ("cash", 14_000),
    ]
    assert data["total"] == 54_000
    assert data["transfers"][0] == {
        "date": "2001-05-10",
        "from": "bank",
        "to": "cash",
        "amount": 10_000,
        "note": None,
    }


def test_month_and_year_data(conn: psycopg.Connection) -> None:
    setup(conn)
    save_transaction(
        conn, Transaction(OPENED, 30_000, "income", "client", engine="side", project="dance site")
    )
    save_transaction(conn, Transaction(OPENED, 15_000, "income", "allowance", from_parents=True))
    save_transaction(conn, Transaction(OPENED, 5_000, "expense", "food"))
    save_transaction(conn, Transaction(OPENED, 20_000, "expense", "boarding", from_parents=True))

    month = dashboard.month_data(conn, TODAY)
    year = dashboard.year_data(conn, 2001)

    assert (month["income"], month["own_income"], month["expenses"]) == (45_000, 30_000, 5_000)
    assert (month["parents_gave"], month["parents_paid"]) == (15_000, 20_000)
    assert month["cost_of_living"] == 25_000
    assert month["projects"] == {"dance site": 30_000}
    assert month["sources"] == {"side": 30_000, "parents": 15_000}
    assert year["months"] == [
        {
            "month": "2001-05",
            "earned": 30_000,
            "parents_gave": 15_000,
            "spent": 5_000,
            "parents_paid": 20_000,
            "saved": 40_000,
        }
    ]
    assert year["totals"]["saved"] == 40_000


def test_goals_and_forecast_data(conn: psycopg.Connection) -> None:
    setup(conn)
    db.save_rank(conn, Rank(1, "Foundation", 1_055_000, date(2002, 5, 31), "fund"))
    db.save_rank(conn, Rank(2, "Steady", 50_000, date(2002, 5, 31), "salary"))

    goals = dashboard.goals_data(conn, TODAY)
    forecast = dashboard.forecast_data(conn, TODAY, 100_000, 1)

    fund, salary = goals["ranks"]
    assert (fund["current"], fund["is_balance"], fund["needed_monthly"]) == (55_000, True, 83_334)
    assert salary["is_balance"] is False and salary["needed_monthly"] is None
    assert forecast["months"] == 10  # 1,000,000 more at 100,000 a month
    assert forecast["reach_month"] == "2002-03"
    assert forecast["months_late"] == -2  # deadline is 12 months away
    assert "isn't a net worth" in dashboard.forecast_data(conn, TODAY, 1, 2)["message"]
