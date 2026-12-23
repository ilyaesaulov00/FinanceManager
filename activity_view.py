"""Читаемые подписи для истории. В интерфейс попадают только поля из списка ниже."""

import json
from decimal import Decimal
from html import escape
from datetime import date


def amount(v):
    return (
        f"{Decimal(v):,.2f}".replace(",", " ").replace(".", ",").removesuffix(",00")
        + " ₽"
    )


def describe(entity, action, status, before, after, cats):
    old = json.loads(before or "{}", parse_float=Decimal) or {}
    new = json.loads(after or "{}", parse_float=Decimal) or {}
    if entity == "Категория":
        label = f"«{new['name']}»" if new.get("name") else ""
        return " · ".join(filter(None, [action, label, new.get("Причина")]))
    if status == "Отказ":
        return f"{entity} · {action.lower()}. " + new.get(
            "Причина", "Причина не записана."
        )
    if action == "Восстановление":
        return "Финансовые данные восстановлены из резервной копии"
    record = new or old

    def category(key):
        return cats[key].name if key in cats else "Без категории"

    if entity == "Цель":
        name = record.get("name", "")
        if action in ("Пополнение", "Снятие") and old and new:
            delta = abs(new["reserved_amount"] - old["reserved_amount"])
            return f"{action} · «{name}» · {amount(delta)}. В резерве {amount(new['reserved_amount'])}"
        return (
            f"{action} цели «{name}» · {amount(record['target_amount'])}"
            if record
            else action + " цели"
        )
    name = category(record.get("category_id"))
    if entity == "Бюджет":
        title = f"Бюджет «{name}» · {date.fromisoformat(record['period']):%m.%Y}"
        fields = [("limit_amount", "Лимит", amount)]
    elif entity == "Операция":
        cat = cats.get(record.get("category_id"))
        kind = ("Доход" if cat.is_income() else "Расход") if cat else entity
        title = f"{kind} · {name}"
        fields = [
            ("category_id", "Категория", category),
            ("amount", "Сумма", amount),
            (
                "transaction_date",
                "Дата",
                lambda d: date.fromisoformat(d).strftime("%d.%m.%Y"),
            ),
            (
                "description",
                "Комментарий",
                lambda s: f"«{s}»" if s else "без комментария",
            ),
        ]
    else:
        return f"{entity} · {action}"
    if old and new:
        changes = [
            f"{label} {fmt(old[key])} → {fmt(new[key])}"
            for key, label, fmt in fields
            if key in old and key in new and old[key] != new[key]
        ]
        return " · ".join([action, title, *changes])
    details = [
        action,
        title,
        amount(record["amount"] if entity == "Операция" else record["limit_amount"]),
    ]
    if record.get("description"):
        details.append(record["description"])
    return " · ".join(details)


def entry(stamp, title, status):
    ok = status == "Успех"
    return (
        f'<div class="eventrow"><time>{stamp.astimezone():%d.%m.%Y · %H:%M:%S}</time>'
        f'<div>{escape(title)}</div><span class="{"passed" if ok else "denied"}">'
        f"{'Успешно' if ok else 'Отклонено'}</span></div>"
    )
