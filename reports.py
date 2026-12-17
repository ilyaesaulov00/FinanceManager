"""Расчёты и CSV не зависят от Streamlit."""

import csv
from collections import defaultdict
from decimal import Decimal
from io import StringIO

from operations import search
from models import money

SORT = {
    "Дата": lambda t: t.day,
    "Сумма": lambda t: t.amount,
    "Категория": lambda t: t.category.name.casefold(),
    "Номер": lambda t: t.id,
}


def select(
    items,
    query="",
    kind=None,
    start=None,
    end=None,
    categories=(),
    low="",
    high="",
    order="Дата",
    descending=True,
):
    minimum = money(low, True) if low != "" else Decimal(0)
    maximum = money(high, True) if high != "" else None
    if maximum is not None and maximum < minimum:
        raise ValueError("Минимальная сумма больше максимальной")
    if order not in SORT:
        raise ValueError("Выберите поле сортировки")
    result = [
        t
        for t in search(items, query, kind, start, end)
        if (not categories or t.category.name in categories)
        and t.amount >= minimum
        and (maximum is None or t.amount <= maximum)
    ]
    return sorted(result, key=lambda t: (SORT[order](t), t.id), reverse=descending)


def summary(items, start, end):
    by_category = defaultdict(Decimal)
    months = {}
    totals = [Decimal(0), Decimal(0)]
    rows = search(items, start=start, end=end)
    count = 0
    largest = Decimal(0)
    for t in rows:
        index = 0 if t.category.is_income() else 1
        totals[index] += t.amount
        months.setdefault(t.day.strftime("%Y-%m"), [Decimal(0), Decimal(0)])[index] += (
            t.amount
        )
        if index:
            by_category[t.category.name] += t.amount
            count += 1
            largest = max(largest, t.amount)
    income, expense = totals
    metrics = {
        "Доходы": income,
        "Расходы": expense,
        "Разница": income - expense,
        "Всего операций": len(rows),
        "Средний расход": round(expense / count, 2) if count else Decimal(0),
        "Крупнейший расход": largest,
    }
    return (
        metrics,
        dict(sorted(by_category.items(), key=lambda x: -x[1])),
        dict(sorted(months.items())),
    )


def encode(rows):
    def cell(value):
        if isinstance(value, Decimal):
            return f"{value:.2f}".replace(".", ",")
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    stream = StringIO(newline="")
    writer = csv.writer(stream, delimiter=";")
    for row in rows:
        writer.writerow([cell(v) for v in row])
    return stream.getvalue().encode("utf-8-sig")


def transactions_csv(items):
    return encode(
        [["Номер", "Дата", "Тип", "Категория", "Сумма (₽)", "Комментарий"]]
        + [
            [
                t.id,
                t.day,
                "Доход" if t.category.is_income() else "Расход",
                t.category.name,
                t.amount,
                t.note,
            ]
            for t in items
        ]
    )


def report_csv(metrics, categories, months, start, end):
    rows = [
        ["Начало периода", start],
        ["Конец периода", end],
        ["Показатель", "Значение (₽ или шт.)"],
        *metrics.items(),
        [],
        ["Категория", "Расходы (₽)"],
        *categories.items(),
        [],
        ["Месяц", "Доходы (₽)", "Расходы (₽)"],
    ]
    return encode(rows + [[m, *pair] for m, pair in months.items()])
