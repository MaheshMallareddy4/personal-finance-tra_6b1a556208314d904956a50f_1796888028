"""Framework-independent OOP model. Money is always integer minor units."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Iterable

MAX_CENTS = 999_999_999_999


def parse_money(value: str) -> int:
    """Reject rounding, nonfinite values and out-of-range amounts."""
    if not isinstance(value, str) or not value or len(value) > 32:
        raise ValueError("amount must be a decimal string")
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount <= 0 or amount > Decimal(MAX_CENTS) / 100:
            raise ValueError("amount is outside the supported range")
        cents = amount * 100
        if cents != cents.to_integral_value():
            raise ValueError("amount must have at most two decimal places")
        return int(cents)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal amount") from exc


def money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    whole, fraction = divmod(abs(cents), 100)
    return f"{sign}{whole}.{fraction:02d}"


@dataclass(frozen=True)
class Transaction(ABC):
    amount_cents: int
    category_id: int
    occurred_on: date
    description: str = ""

    def __post_init__(self):
        if type(self.amount_cents) is not int or not 0 < self.amount_cents <= MAX_CENTS:
            raise ValueError("invalid amount in minor units")
        if type(self.category_id) is not int or self.category_id <= 0:
            raise ValueError("category_id must be positive")
        if type(self.occurred_on) is not date:
            raise ValueError("occurred_on must be a date")
        if not isinstance(self.description, str) or len(self.description) > 500:
            raise ValueError("description exceeds 500 characters")

    @property
    @abstractmethod
    def kind(self) -> str: ...

    @property
    @abstractmethod
    def signed_cents(self) -> int: ...


@dataclass(frozen=True)
class Income(Transaction):
    @property
    def kind(self) -> str:
        return "income"

    @property
    def signed_cents(self) -> int:
        return self.amount_cents


@dataclass(frozen=True)
class Expense(Transaction):
    @property
    def kind(self) -> str:
        return "expense"

    @property
    def signed_cents(self) -> int:
        return -self.amount_cents


class Ledger:
    """One-pass O(n) report; O(k) space for k distinct categories."""

    def summarize(self, transactions: Iterable[Transaction]) -> dict:
        income = expense = count = 0
        groups: dict[int, dict] = {}
        for item in transactions:
            count += 1
            if item.kind == "income":
                income += item.amount_cents
            else:
                expense += item.amount_cents
            bucket = groups.setdefault(item.category_id, {"income": 0, "expense": 0})
            bucket[item.kind] += item.amount_cents
        return {
            "count": count, "income": money(income), "expense": money(expense),
            "balance": money(income - expense),
            "by_category": [{"category_id": key, "income": money(value["income"]),
                             "expense": money(value["expense"]),
                             "balance": money(value["income"] - value["expense"])}
                            for key, value in groups.items()],
        }
