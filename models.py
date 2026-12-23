"""Модели предметной области. Суммы в рублях, даты без времени."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


def money(value, allow_zero=False):
    raw = str(value).strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,2})?", raw):
        raise ValueError(
            "Укажите сумму до 12 цифр и не более двух знаков после запятой"
        )
    result = Decimal(raw)
    if not allow_zero and not result:
        raise ValueError("Сумма должна быть положительной")
    return result.quantize(Decimal("0.01"))


def check_date(day):
    if type(day) is not date:
        raise ValueError("Некорректная дата")
    return day


def title(name):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100 or "\x00" in name:
        raise ValueError("Название должно содержать от 1 до 100 символов")
    return name.strip()


@dataclass(frozen=True)
class Category:
    name: str
    kind: str
    id: int | None = None
    archived_at: datetime | None = None
    personal: bool = False

    def require_active(self):
        if self.archived_at is not None:
            raise ValueError("Категория в архиве. Сначала восстановите её.")

    def __post_init__(self):
        object.__setattr__(self, "name", title(self.name))
        if self.kind not in ("income", "expense"):
            raise ValueError("Неизвестный тип категории")

    def is_income(self):
        return self.kind == "income"


@dataclass(frozen=True)
class Transaction:
    id: int
    category: Category
    amount: Decimal
    day: date
    note: str = ""

    def __post_init__(self):
        if (
            type(self.id) is not int
            or self.id <= 0
            or not isinstance(self.category, Category)
        ):
            raise ValueError("Неверный номер или категория")
        if check_date(self.day) > date.today():
            raise ValueError("Нельзя записывать будущие операции")
        if (
            not isinstance(self.note, str)
            or len(self.note) > 250
            or "\x00" in self.note
        ):
            raise ValueError("Некорректный комментарий")
        object.__setattr__(self, "amount", money(self.amount))

    def signed(self):
        return self.amount if self.category.is_income() else -self.amount


@dataclass(frozen=True)
class Budget:
    category: Category
    period: date
    limit: Decimal

    def __post_init__(self):
        if not isinstance(self.category, Category) or self.category.is_income():
            raise ValueError("Лимит задаётся для категории расходов")
        object.__setattr__(self, "period", check_date(self.period).replace(day=1))
        object.__setattr__(self, "limit", money(self.limit))

    def matches(self, item):
        return item.category == self.category and item.day.replace(day=1) == self.period


@dataclass(frozen=True)
class Goal:
    name: str
    target: Decimal
    reserved: Decimal = Decimal(0)

    def __post_init__(self):
        object.__setattr__(self, "name", title(self.name))
        object.__setattr__(self, "target", money(self.target))
        object.__setattr__(self, "reserved", money(self.reserved, True))
        if self.reserved > self.target:
            raise ValueError("Нельзя отложить больше стоимости покупки")

    def remaining(self):
        return self.target - self.reserved
