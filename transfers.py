"""Проверка CSV и запись личных операций. Предпросмотр не меняет БД."""

import csv
import io
import re
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from hashlib import sha256

import accounts
import db
import operations
from models import Transaction

FIELDS = ["Дата", "Тип", "Категория", "Сумма (₽)", "Комментарий"]
MAX_ROWS = 1000


@contextmanager
def locked():
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(284109)")
        user = accounts.require(conn, "write")
        yield conn, user.id, db._load(conn)


def parse(name, data):
    if not name.lower().endswith(".csv") or not data or len(data) > 2_000_000:
        raise ValueError("Нужен непустой CSV до 2 МБ")
    try:
        text = data.decode("utf-8-sig")
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=";", strict=True)
        header = next(reader, [])
        if header not in (FIELDS, ["Номер", *FIELDS]):
            raise ValueError(
                "Неверные столбцы. Скачайте образец CSV и сохраните порядок полей."
            )
        rows = []
        while True:
            line = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            if len(rows) >= MAX_ROWS:
                raise ValueError("Максимум 1000 строк данных")
            rows.append((line, row[-5:] if len(row) == len(header) else None))
        if not rows:
            raise ValueError("В файле нет записей")
        return rows
    except UnicodeError as exc:
        raise ValueError("Сохраните CSV в кодировке UTF-8") from exc
    except csv.Error as exc:
        raise ValueError(
            f"Ошибка структуры CSV около строки {reader.line_num}"
        ) from exc


def candidate(row, cats, number):
    if row is None:
        raise ValueError("Неверное количество столбцов")
    day, kind, label, amount, note = [v.strip() for v in row]
    for field, value in zip(FIELDS[:4], (day, kind, label, amount)):
        if not value:
            raise ValueError("Не заполнено поле «" + field + "»")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        raise ValueError("Ожидается дата ГГГГ-ММ-ДД")
    try:
        day = date.fromisoformat(day)
    except ValueError as exc:
        raise ValueError("Некорректная дата") from exc
    if label not in cats:
        raise ValueError("Категория не найдена")
    cid, category = cats[label]
    category.require_active()
    if kind != ("Доход" if category.is_income() else "Расход"):
        raise ValueError("Тип не соответствует категории")
    if re.match(r"^'\s*[=+@-]", note):
        note = note[1:]
    return cid, Transaction(number, category, amount, day, note)


def import_csv(name, data, *, confirm=False, snapshot=None):
    rows = parse(name, data)
    result = []
    with locked() as (conn, uid, state):
        if confirm and snapshot != state:
            raise ValueError("Данные изменились. Проверьте предпросмотр повторно.")
        cats, items, _, goal = state
        by_name = {cat.name: (key, cat) for key, cat in cats.items()}
        by_name.update(
            {cat.name: (key, cat) for key, cat in cats.items() if not cat.archived_at}
        )
        reserved = goal.reserved if goal else 0
        base = max((t.id for t in items), default=0)
        keys = {
            r[0]
            for r in conn.execute(
                "SELECT import_key FROM transactions WHERE owner_id=%s AND import_key IS NOT NULL",
                (uid,),
            )
        }
        fingerprint = sha256(data).hexdigest()
        for line, row in rows:
            entry = {"Строка": line, **dict(zip(FIELDS, row or [""] * 5))}
            result.append(entry)
            key = f"{fingerprint}:{line}"
            try:
                cid, item = candidate(row, by_name, base + line)
                if key in keys or operations.duplicate(items, item):
                    raise ValueError("Дубликат операции")
                items = operations.change(items, None, item, reserved)
            except ValueError as exc:
                entry["Причина"] = str(exc)
                continue
            if confirm:
                saved = replace(item, id=db.new_id(conn))
                db.save_item(conn, saved, cid, import_key=key)
            entry["Причина"] = ""
    return result


def bulk(snapshot, numbers, action, category_id=None):
    if action not in ("bulk_delete", "bulk_category"):
        raise ValueError("Неизвестная команда")
    if (
        not numbers
        or any(type(n) is not int or n <= 0 or n > 2147483647 for n in numbers)
        or len(set(numbers)) != len(numbers)
    ):
        raise ValueError("Выберите неповторяющиеся номера операций")
    result = []
    with locked() as (conn, uid, state):
        if snapshot != state:
            raise ValueError("Данные изменились. Проверьте выбор повторно.")
        cats, items, _, goal = state
        reserved = goal.reserved if goal else 0
        target = cats.get(category_id)
        conn.execute("SELECT set_config('finance.batch',%s,true)", (action,))
        for number in numbers:
            error = ""
            try:
                current = operations.find(items, number)
                new = None
                if action == "bulk_category":
                    if target is None:
                        raise ValueError("Выберите категорию")
                    target.require_active()
                    if current.category.kind != target.kind:
                        raise ValueError("Нельзя менять тип операции")
                    if current.category == target:
                        raise ValueError("Категория уже назначена")
                    new = replace(current, category=target)
                    if operations.duplicate(items, new):
                        raise ValueError("Возникнет дубликат")
                items = operations.change(items, number, new, reserved)
            except ValueError as exc:
                error = str(exc)
                conn.execute(
                    """INSERT INTO audit_log(action,entity,object_id,result,after_data)
                    VALUES(%s,'transactions',%s,'Отказ',jsonb_build_object('Причина',%s::text))""",
                    (action, number, error),
                )
            else:
                if new is None:
                    conn.execute(
                        "DELETE FROM transactions WHERE owner_id=%s AND id=%s",
                        (uid, number),
                    )
                else:
                    db.save_item(conn, new, category_id, editing=True)
            result.append({"Номер": number, "Причина": error})
    return result
