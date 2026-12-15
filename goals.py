from dataclasses import replace

from models import Category, Goal, Transaction, check_date, money
from operations import available, change, validate


def require(goal):
    if not isinstance(goal, Goal):
        raise ValueError("Сначала создайте цель")
    return goal


def create(current, name, target):
    if current is not None:
        raise ValueError("Уже есть активная цель")
    return Goal(name, target)


def reserve(goal, amount, items):
    require(goal)
    amount = money(amount)
    if amount > available(items, goal.reserved):
        raise ValueError("Недостаточно доступных денег")
    return replace(goal, reserved=goal.reserved + amount)


def release(goal, amount):
    require(goal)
    amount = money(amount)
    if amount > goal.reserved:
        raise ValueError("В резерве меньше денег")
    return replace(goal, reserved=goal.reserved - amount)


def purchase(goal, items, category, day, number):
    if require(goal).remaining():
        raise ValueError("Сумма ещё не накоплена")
    if not isinstance(category, Category) or category.is_income():
        raise ValueError("Выберите категорию расходов")
    item = Transaction(number, category, goal.target, day, goal.name)
    return change(items, None, item), None


def forecast(goal, items, today):
    """Число месяцев и пояснение. Месяц первой записи исключается."""
    require(goal)
    validate(items)
    check_date(today)
    if any(t.day > today for t in items):
        raise ValueError("Есть операции позже даты прогноза")
    if not goal.remaining():
        return 0, "Цель достигнута"
    if not items:
        return None, "Нет истории операций"

    def month(day):
        return day.year * 12 + day.month

    end = month(today)
    start = max(end - 3, min(month(t.day) for t in items) + 1)
    count = end - start
    if count <= 0:
        return None, "Нет полных месяцев наблюдения"
    total = sum(t.signed() for t in items if start <= month(t.day) < end)
    if total <= 0:
        return None, "Нет положительного среднемесячного остатка"
    # Округление вверх без промежуточного округления среднего.
    cents = int(goal.remaining() * 100) * count
    surplus = int(total * 100)
    return (
        cents + surplus - 1
    ) // surplus, f"Средний остаток за {count} мес. — {total / count:.2f} ₽/мес."
