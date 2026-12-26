"""Integration tests: the monthly forecast job and the forecasts report."""

from datetime import date

import psycopg

from aperture import db
from aperture.models import BudgetSettings, ForecastEntry, Transaction
from aperture.reports import forecasts_report, log_forecast


def add_month(conn: psycopg.Connection, month: int, income: int, spent: int) -> None:
    db.insert_transaction(conn, Transaction(date(2001, month, 1), income, "income", "pay"))
    db.insert_transaction(conn, Transaction(date(2001, month, 9), spent, "expense", "food"))


def test_job_predicts_then_fills_in_the_actual(conn: psycopg.Connection) -> None:
    for month in (3, 4, 5):
        add_month(conn, month, 100_000, 40_000)

    assert log_forecast(conn, date(2001, 6, 1)) == "Saved prediction for 2001-06: Rs 60,000."
    assert log_forecast(conn, date(2001, 6, 20)) == "Already have a prediction for 2001-06."

    add_month(conn, 6, 100_000, 45_000)
    assert log_forecast(conn, date(2001, 7, 1)).splitlines() == [
        "Filled in 2001-06: predicted Rs 60,000, actual Rs 55,000.",
        "Saved prediction for 2001-07: Rs 58,333.",
    ]
    assert [
        (e.for_month, e.predicted_saving, e.actual_saving) for e in db.list_forecasts(conn)
    ] == [
        (date(2001, 6, 1), 60_000, 55_000),
        (date(2001, 7, 1), 58_333, None),
    ]


def test_job_uses_the_savings_target_without_history(conn: psycopg.Connection) -> None:
    assert "no prediction" in log_forecast(conn, date(2001, 6, 1))

    db.save_budget_settings(conn, BudgetSettings(100_000, 25_000, date(2001, 7, 1)))
    assert log_forecast(conn, date(2001, 6, 1)) == "Saved prediction for 2001-06: Rs 25,000."


def test_fill_actual_leaves_filled_rows_alone(conn: psycopg.Connection) -> None:
    db.insert_forecast(conn, ForecastEntry(date(2001, 5, 1), date(2001, 5, 1), 100, 90))
    db.fill_actual_saving(conn, date(2001, 5, 1), 1)

    assert db.list_forecasts(conn)[0].actual_saving == 90


def test_forecasts_report(conn: psycopg.Connection) -> None:
    assert forecasts_report(conn) == "No predictions yet. Run log-forecast."

    db.insert_forecast(conn, ForecastEntry(date(2001, 5, 1), date(2001, 5, 1), 60_000, 55_000))
    db.insert_forecast(conn, ForecastEntry(date(2001, 6, 1), date(2001, 6, 1), 58_333))

    assert forecasts_report(conn).splitlines() == [
        "Month     Predicted        Actual           Difference",
        "2001-05   Rs     60,000  Rs     55,000  -5,000",
        "2001-06   Rs     58,333  pending",
        "",
        "On average the prediction was off by Rs 5,000.",
    ]
