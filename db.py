"""Доступ к локальной базе. Одна команда пользователя — одна транзакция."""

import os
from pathlib import Path

import psycopg

import goals
from models import Budget, Category, Goal, Transaction
from operations import change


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


def save_item(db, item, cat_id):
    db.execute(
        """INSERT INTO transactions(id,category_id,amount,transaction_date,description)
      VALUES (%s,%s,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET category_id=excluded.category_id,
      amount=excluded.amount,transaction_date=excluded.transaction_date,description=excluded.description""",
        (item.id, cat_id, item.amount, item.day, item.note),
    )


def apply(snapshot, action, cat_id=None, amount=None, day=None, note="", number=None):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(284109)")
        current = load(db)
        if current != snapshot:
            raise ValueError("Данные изменились в другой вкладке. Обновите страницу")
        cats, items, _limits, goal = current
        category = cats.get(cat_id)
        if action in ("save", "budget", "buy") and category is None:
            raise ValueError("Категория не найдена")
        reserved = goal.reserved if goal else 0
        if action == "save":
            item = Transaction(
                new_id(db) if number is None else number, category, amount, day, note
            )
            change(items, number, item, reserved)
            save_item(db, item, cat_id)
        elif action == "delete":
            change(items, number, None, reserved)
            db.execute("DELETE FROM transactions WHERE id=%s", (number,))
        elif action == "budget":
            limit = Budget(category, day, amount)
            db.execute(
                """INSERT INTO budgets(category_id,period,limit_amount) VALUES (%s,%s,%s)
            ON CONFLICT(category_id,period) DO UPDATE SET limit_amount=excluded.limit_amount""",
                (cat_id, limit.period, limit.limit),
            )
        else:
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
