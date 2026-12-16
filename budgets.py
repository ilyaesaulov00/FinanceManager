from decimal import Decimal

from models import Budget
from operations import validate


def spent(budget, items):
    if not isinstance(budget, Budget):
        raise ValueError("Сначала установите лимит")
    validate(items)
    return sum((t.amount for t in items if budget.matches(t)), Decimal("0.00"))


def status(left):
    if left < 0:
        return "Перерасход"
    return "Лимит исчерпан" if left == 0 else "В пределах лимита"


def calculate(budget, items):
    total = spent(budget, items)
    left = budget.limit - total
    percent = round(total * 100 / budget.limit, 2)
    return total, left, percent, status(left)


def search(limits, query="", month=None):
    text = query.strip().casefold()
    return [
        b
        for b in limits
        if text in b.category.name.casefold()
        and (month is None or b.period == month.replace(day=1))
    ]


def find(limits, category, month):
    for limit in search(limits, month=month):
        if limit.category == category:
            return limit
    raise ValueError("Лимит не найден")
