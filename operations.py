from decimal import Decimal

from models import Transaction, money


def validate(items):
    if not isinstance(items, (tuple, list)) or not all(
        isinstance(t, Transaction) for t in items
    ):
        raise ValueError("Ожидается список операций")
    if len({t.id for t in items}) != len(items):
        raise ValueError("Повтор номера операции")


def balance(items):
    validate(items)
    return sum((t.signed() for t in items), Decimal("0.00"))


def available(items, reserved=0):
    return balance(items) - money(reserved, True)


def find(items, number):
    validate(items)
    for t in items:
        if type(number) is int and t.id == number:
            return t
    raise ValueError("Операция не найдена")


def change(items, number, new, reserved=0):
    """Добавить, заменить или удалить запись, не меняя исходные данные."""
    validate(items)
    if number is not None:
        find(items, number)
    if new is None and number is None:
        raise ValueError("Не выбрана операция")
    if new is not None and (
        not isinstance(new, Transaction) or (number is not None and new.id != number)
    ):
        raise ValueError("Неверная замена")
    result = [t for t in items if t.id != number]
    if new is not None:
        result.append(new)
    if available(result, reserved) < 0:
        raise ValueError(
            "Недостаточно доступных денег. Проверьте сумму или снимите резерв"
        )
    return result


def search(items, query="", kind=None, start=None, end=None):
    """Фильтр истории по включительным датам и тексту."""
    validate(items)
    if start and end and start > end:
        raise ValueError("Начало периода позже окончания")
    text = query.strip().casefold()
    return [
        t
        for t in items
        if (not kind or t.category.kind == kind)
        and (not start or t.day >= start)
        and (not end or t.day <= end)
        and text in (t.category.name + " " + t.note).casefold()
    ]


def duplicate(items, item):
    """Совпавшие покупки можно сохранить после явного подтверждения."""
    return any(
        t.id != item.id
        and t.day == item.day
        and t.category == item.category
        and t.amount == item.amount
        and t.note.strip().casefold() == item.note.strip().casefold()
        for t in items
    )
