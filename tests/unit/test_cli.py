"""Unit tests for CLI parsing, categories and the test-database guard (no database)."""

from datetime import date

import pytest

from aperture.cli import build_parser, main, month_range
from aperture.db import same_host
from aperture.models import normalize_category


def test_month_range_covers_the_whole_month() -> None:
    assert month_range("2026-12") == (date(2026, 12, 1), date(2026, 12, 31))
    assert month_range("2028-02") == (date(2028, 2, 1), date(2028, 2, 29))


def test_normalize_category() -> None:
    assert normalize_category("  Food ") == "food"
    with pytest.raises(ValueError, match="blank"):
        normalize_category("   ")


@pytest.mark.parametrize(
    "argv",
    [
        ["add", "expense", "0", "food"],
        ["add", "expense", "-5", "food"],
        ["add", "expense", "10.5", "food"],
        ["add", "gift", "10", "food"],
        ["add", "expense", "10", " "],
        ["add", "expense", "10", "food", "--date", "2026-13-01"],
        ["add", "expense", "10", "food", "--engine", "salary"],
        ["list", "--month", "December"],
        ["set-balance", "lots"],
        ["set-budget", "--income", "1000", "--savings", "100"],
        ["set-budget", "--income", "1000", "--savings", "-1", "--next-income", "2026-12-25"],
        ["add-bill", "rent", "0", "5"],
        ["add-bill", "rent", "1000", "32"],
        ["month", "--month", "2026-13"],
        ["add-rank", "1", "Foundation", "1000000", "2027-06-30"],
        ["add-rank", "0", "Foundation", "1000000", "2027-06-30", "--kind", "fund"],
        ["add-rank", "1", "Foundation", "0", "2027-06-30", "--kind", "fund"],
        ["add-rank", "1", "Foundation", "1000000", "June", "--kind", "fund"],
        ["add-rank", "1", "Foundation", "1000000", "2027-06-30", "--kind", "car"],
        ["log-forecast", "2026-12"],
        ["forecasts", "--month", "2026-12"],
    ],
)
def test_bad_commands_are_rejected(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as error:
        main(argv)
    assert error.value.code == 2


def test_add_parses_options() -> None:
    args = build_parser().parse_args(["add", "income", "500", "Pay", "--engine", "salary"])

    assert (args.type, args.amount, args.category, args.engine) == ("income", 500, "pay", "salary")
    assert args.date is None


def test_same_host_ignores_pooling() -> None:
    direct = "postgresql://u:p@ep-one.example.neon.tech/db"
    pooled = "postgresql://u:p@ep-one-pooler.example.neon.tech/db?sslmode=require"
    other = "postgresql://u:p@ep-two.example.neon.tech/db"

    assert same_host(direct, pooled)
    assert not same_host(direct, other)


def test_month_parses_the_month() -> None:
    args = build_parser().parse_args(["month", "--month", "2026-02"])

    assert args.month == (date(2026, 2, 1), date(2026, 2, 28))


def test_add_rank_parses_options() -> None:
    argv = ["add-rank", "3", "Foundation", "1000000", "2027-06-30", "--kind", "fund"]
    args = build_parser().parse_args(argv)

    assert (args.rank, args.name, args.target, args.kind) == (3, "Foundation", 1_000_000, "fund")
    assert args.deadline == date(2027, 6, 30)
