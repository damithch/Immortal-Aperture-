"""Wallet balances. Pure functions: no database, just values in and answers out."""

from datetime import date

from aperture.models import Transaction, Transfer, Wallet


def wallet_balance(
    wallet: Wallet, transactions: list[Transaction], transfers: list[Transfer], day: date
) -> int:
    """Balance of `wallet` before any of `day`'s transactions.

    Starts from the opening balance and applies everything tagged to this wallet from the
    day it was opened up to the day before `day`: income adds, spending subtracts, and
    transfers move money in or out.
    """
    balance = wallet.opening_balance
    for t in transactions:
        if t.wallet == wallet.name and wallet.opened_on <= t.date < day:
            balance += t.amount if t.type == "income" else -t.amount
    for transfer in transfers:
        if wallet.opened_on <= transfer.date < day:
            if transfer.to_wallet == wallet.name:
                balance += transfer.amount
            if transfer.from_wallet == wallet.name:
                balance -= transfer.amount
    return balance


def wallet_balances(
    wallets: list[Wallet], transactions: list[Transaction], transfers: list[Transfer], day: date
) -> dict[str, int]:
    """Balance of every wallet before `day`'s transactions, in the order given."""
    return {w.name: wallet_balance(w, transactions, transfers, day) for w in wallets}


def total_balance(balances: dict[str, int]) -> int:
    """All your money across wallets. A card you owe on counts as negative."""
    return sum(balances.values())
