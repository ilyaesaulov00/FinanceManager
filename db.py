"""Доступ к локальной базе. Одна команда пользователя — одна транзакция."""

import os
from datetime import date
from pathlib import Path

import psycopg

import goals
from models import Budget, Category, Goal, Transaction
from operations import change, duplicate


def connect(database=None):
    return psycopg.connect(
        host=os.getenv("PGHOST", "127.0.0.1"),
        port=os.getenv("PGPORT", "5432"),
        user=os.getenv("PGUSER", "postgres"),
        dbname=database or os.getenv("PGDATABASE", "finance"),
        connect_timeout=5,
    )


def init():
    with connect() as db:
        db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))


def load(db):
    cats = {
        i: Category(n, k)
        for i, n, k in db.execute("SELECT id,name,type FROM categories ORDER BY id")
    }
    items = [
        Transaction(i, cats[c], a, d, n)
        for i, c, a, d, n in db.execute(
            "SELECT id,category_id,amount,transaction_date,description FROM transactions ORDER BY transaction_date DESC,id DESC"
        )
    ]
    limits = [
        Budget(cats[c], d, a)
        for c, d, a in db.execute(
            "SELECT category_id,period,limit_amount FROM budgets ORDER BY period DESC,id"
        )
    ]
    row = db.execute("SELECT name,target_amount,reserved_amount FROM goals").fetchone()
    return cats, items, limits, Goal(*row) if row else None


def read():
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return load(db)


def new_id(db):
    return db.execute(
        "SELECT nextval(pg_get_serial_sequence('transactions','id'))"
    ).fetchone()[0]


def save_item(db, item, cat_id, editing=False):
    params = (cat_id, item.amount, item.day, item.note, item.id)
    if editing:
        db.execute(
            """UPDATE transactions SET category_id=%s,amount=%s,
            transaction_date=%s,description=%s WHERE id=%s""",
            params,
        )
    else:
        db.execute(
            """INSERT INTO transactions(category_id,amount,transaction_date,description,id)
            VALUES (%s,%s,%s,%s,%s)""",
            params,
        )


def write_limit(db, action, cat_id, category, day, amount, limits):
    from models import check_date
    import budgets

    period = check_date(day).replace(day=1)
    if action == "add_budget":
        limit = Budget(category, period, amount)
        if limit.category in [b.category for b in budgets.search(limits, month=period)]:
            raise ValueError("Лимит уже существует. Выберите его для изменения")
        db.execute(
            "INSERT INTO budgets(category_id,period,limit_amount) VALUES (%s,%s,%s)",
            (cat_id, period, limit.limit),
        )
        return
    budgets.find(limits, category, period)
    if action == "delete_budget":
        db.execute(
            "DELETE FROM budgets WHERE category_id=%s AND period=%s", (cat_id, period)
        )
    else:
        limit = Budget(category, period, amount)
        db.execute(
            "UPDATE budgets SET limit_amount=%s WHERE category_id=%s AND period=%s",
            (limit.limit, cat_id, period),
        )


def write_goal(db, action, goal, items, amount, note, category, day, cat_id):
    if action == "create":
        goal = goals.create(goal, note, amount)
    elif action == "reserve":
        goal = goals.reserve(goal, amount, items)
    elif action == "release":
        goal = goals.release(goal, amount)
    elif action == "cancel":
        goals.require(goal)
        goal = None
    elif action == "buy":
        result, goal = goals.purchase(goal, items, category, day, new_id(db))
        save_item(db, result[-1], cat_id)
    else:
        raise ValueError("Неизвестная команда")
    if goal is None:
        db.execute("DELETE FROM goals WHERE id=1")
    else:
        db.execute(
            """INSERT INTO goals(id,name,target_amount,reserved_amount)
            VALUES (1,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET
            reserved_amount=excluded.reserved_amount""",
            (goal.name, goal.target, goal.reserved),
        )


def _apply(
    snapshot,
    action,
    cat_id=None,
    amount=None,
    day=None,
    note="",
    number=None,
    confirm_repeat=False,
):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(284109)")
        current = load(db)
        if current != snapshot:
            raise ValueError("Данные изменились в другой вкладке. Обновите страницу")
        cats, items, limits, goal = current
        category = cats.get(cat_id)
        limit_actions = ("add_budget", "budget", "delete_budget")
        if action in ("save", "buy", *limit_actions) and category is None:
            raise ValueError("Категория не найдена")
        reserved = goal.reserved if goal else 0
        if action == "save":
            item = Transaction(
                new_id(db) if number is None else number,
                category,
                amount,
                day,
                note.strip() if isinstance(note, str) else note,
            )
            change(items, number, item, reserved)
            if not confirm_repeat and duplicate(items, item):
                raise ValueError(
                    "Такая операция уже есть. Подтвердите повтор, если это отдельная покупка или доход"
                )
            save_item(db, item, cat_id, number is not None)
        elif action == "delete":
            change(items, number, None, reserved)
            db.execute("DELETE FROM transactions WHERE id=%s", (number,))
        elif action in limit_actions:
            write_limit(db, action, cat_id, category, day, amount, limits)
        else:
            write_goal(db, action, goal, items, amount, note, category, day, cat_id)


def apply(
    snapshot,
    action,
    cat_id=None,
    amount=None,
    day=None,
    note="",
    number=None,
    confirm_repeat=False,
):
    """Отказ фиксируется только после отката основной транзакции."""
    try:
        _apply(snapshot, action, cat_id, amount, day, note, number, confirm_repeat)
    except (ValueError, psycopg.IntegrityError, psycopg.errors.RaiseException):
        if action in ("save", "delete"):
            entity = "transactions"
            key = number
        elif action in ("budget", "add_budget", "delete_budget"):
            entity = "budgets"
            key = None
        else:
            entity = "goals"
            key = 1
        with connect() as conn:
            if entity == "budgets" and isinstance(day, date):
                row = conn.execute(
                    "SELECT id FROM budgets WHERE category_id=%s AND period=%s",
                    (cat_id, day.replace(day=1)),
                ).fetchone()
                key = row[0] if row else None
            conn.execute(
                "INSERT INTO audit_log(action,entity,object_id,result) VALUES (%s,%s,%s,'Отказ')",
                (
                    "edit" if action == "save" and number is not None else action,
                    entity,
                    key,
                ),
            )
        raise


def events():
    with connect() as conn:
        return conn.execute("""SELECT created_at,action,entity,object_id,result,
          before_data::text,after_data::text FROM audit_log ORDER BY id DESC""").fetchall()
