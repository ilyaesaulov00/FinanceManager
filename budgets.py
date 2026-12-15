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
