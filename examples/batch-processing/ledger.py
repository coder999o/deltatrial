"""One immutable input and three ways to calculate account balances in cents."""

from itertools import groupby
from operator import itemgetter

Ledger = tuple[tuple[int, int], ...]
Balances = dict[int, int]


def transactions() -> Ledger:
    return tuple((i % 100, i * 37 % 2003 - 1001) for i in range(10_000))


def reference(rows: Ledger) -> Balances:
    """Independently reconcile each account using a sorted journal."""
    groups = groupby(sorted(rows), key=itemgetter(0))
    return {account: sum(cents for _, cents in group) for account, group in groups}


def scan(rows: Ledger) -> tuple[int, Balances]:
    """Baseline. Read the entire journal once per account."""
    balances = {}
    processed = 0
    for account in {key for key, _ in rows}:
        total = 0
        for key, cents in rows:
            if key == account:
                total += cents
                processed += 1
        balances[account] = total
    return processed, balances


def indexed(rows: Ledger) -> tuple[int, Balances]:
    """Accumulate balances in a single pass."""
    balances = {}
    processed = 0
    for account, cents in rows:
        balances[account] = balances.get(account, 0) + cents
        processed += 1
    return processed, balances


def wrong(rows: Ledger) -> tuple[int, Balances]:
    """Simulate an off-by-one bug in the mapping of the 100 account IDs."""
    processed, balances = indexed(rows)
    return processed, {(key + 1) % 100: total for key, total in balances.items()}
