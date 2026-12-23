"""Доступ к локальной базе. Одна команда пользователя — одна транзакция."""

import os
from datetime import date
from pathlib import Path

import psycopg

import goals
import accounts
from models import money, Budget, Category, Goal, Transaction
from operations import change, duplicate


def connect(database=None):
    return psycopg.connect(
        host=os.getenv("PGHOST", "127.0.0.1"),
        port=os.getenv("PGPORT", "5432"),
        user=os.getenv("PGUSER", "postgres"),
        dbname=database or os.getenv("PGDATABASE", "finance"),
        connect_timeout=5,
    )


class NeedAdmin(Exception):
    pass


def init(initial=None):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(284109)")
        db.execute(Path(__file__).with_name("accounts.sql").read_text(encoding="utf-8"))
        if not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            if not initial:
                raise NeedAdmin
            accounts._create(db, *initial, "admin")
        db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        db.execute("DELETE FROM sessions WHERE expires_at<=now()")


def _load(db):
    cats = {
        i: Category(n, k, i, archived, personal)
        for i, n, k, archived, personal in db.execute("""
            SELECT c.id,c.name,c.type,a.archived_at,c.owner_id IS NOT NULL
            FROM categories c LEFT JOIN category_archive a
              ON a.category_id=c.id AND a.owner_id=current_setting('finance.uid')::int
            WHERE c.owner_id IS NULL OR c.owner_id=current_setting('finance.uid')::int
            ORDER BY c.id""")
    }
    items = [
        Transaction(i, cats[c], a, d, n)
        for i, c, a, d, n in db.execute(
            "SELECT id,category_id,amount,transaction_date,description FROM transactions WHERE owner_id=current_setting('finance.uid')::integer ORDER BY transaction_date DESC,id DESC"
        )
    ]
    limits = [
        Budget(cats[c], d, a)
        for c, d, a in db.execute(
            "SELECT category_id,period,limit_amount FROM budgets WHERE owner_id=current_setting('finance.uid')::integer ORDER BY period DESC,id"
        )
    ]
    row = db.execute(
        "SELECT name,target_amount,reserved_amount FROM goals WHERE owner_id=current_setting('finance.uid')::integer"
    ).fetchone()
    return cats, items, limits, Goal(*row) if row else None


def read():
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        accounts.require(db)
        return _load(db)


def new_id(db):
    return db.execute(
        "SELECT nextval(pg_get_serial_sequence('transactions','id'))"
    ).fetchone()[0]


def save_item(db, item, cat_id, editing=False, import_key=None):
    params = (cat_id, item.amount, item.day, item.note, item.id)
    if editing:
        db.execute(
            """UPDATE transactions SET category_id=%s,amount=%s,
            transaction_date=%s,description=%s WHERE owner_id=current_setting('finance.uid')::integer AND id=%s""",
            params,
        )
    else:
        db.execute(
            """INSERT INTO transactions(category_id,amount,transaction_date,description,id,import_key)
            VALUES (%s,%s,%s,%s,%s,%s)""",
            (*params, import_key),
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
            "DELETE FROM budgets WHERE owner_id=current_setting('finance.uid')::integer AND category_id=%s AND period=%s",
            (cat_id, period),
        )
    else:
        limit = Budget(category, period, amount)
        db.execute(
            "UPDATE budgets SET limit_amount=%s WHERE owner_id=current_setting('finance.uid')::integer AND category_id=%s AND period=%s",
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
    # Для покупки и отмены SQL одинаков. Контекст живёт до конца транзакции.
    db.execute("SELECT set_config('finance.goal_action', %s, true)", (action,))
    if goal is None:
        db.execute(
            "DELETE FROM goals WHERE owner_id=current_setting('finance.uid')::integer"
        )
    else:
        db.execute(
            """INSERT INTO goals(id,name,target_amount,reserved_amount)
            VALUES (1,%s,%s,%s) ON CONFLICT(owner_id) DO UPDATE SET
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
        user = accounts.require(db, "write")
        current = _load(db)
        if current != snapshot:
            raise ValueError("Данные изменились в другой вкладке. Обновите страницу")
        cats, items, limits, goal = current
        category = cats.get(cat_id)
        limit_actions = ("add_budget", "budget", "delete_budget")
        if action in ("save", "buy", *limit_actions) and category is None:
            raise ValueError("Категория не найдена")
        if action in ("save", "buy", *limit_actions):
            category.require_active()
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
            db.execute(
                "DELETE FROM transactions WHERE owner_id=current_setting('finance.uid')::integer AND id=%s",
                (number,),
            )
        elif action in limit_actions:
            write_limit(db, action, cat_id, category, day, amount, limits)
        else:
            write_goal(db, action, goal, items, amount, note, category, day, cat_id)
        if action in ("add_budget", "budget"):
            accounts.notify(
                db,
                user.id,
                "Бюджет",
                f"Лимит «{category.name}» на {day:%m.%Y} сохранён",
            )
        if action == "create":
            accounts.notify(db, user.id, "Цель", "Создана новая цель накопления")
        if action == "reserve" and goal.remaining() == money(amount):
            accounts.notify(
                db, user.id, "Накопления", "Цель достигнута. Можно подтвердить покупку"
            )
        if action == "buy":
            accounts.notify(db, user.id, "Покупка", "Покупка записана. Цель закрыта")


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
    except (ValueError, psycopg.IntegrityError, psycopg.errors.RaiseException) as exc:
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
            accounts.require(conn, "write")
            if entity == "budgets" and isinstance(day, date):
                row = conn.execute(
                    "SELECT id FROM budgets WHERE owner_id=current_setting('finance.uid')::integer AND category_id=%s AND period=%s",
                    (cat_id, day.replace(day=1)),
                ).fetchone()
                key = row[0] if row else None
            conn.execute(
                "INSERT INTO audit_log(action,entity,object_id,result,after_data) VALUES (%s,%s,%s,'Отказ',jsonb_build_object('Причина',%s::text))",
                (
                    "edit" if action == "save" and number is not None else action,
                    entity,
                    key,
                    str(exc)
                    if isinstance(exc, ValueError)
                    else "Изменение нарушает ограничения базы данных.",
                ),
            )
        raise


def events():
    with connect() as conn:
        accounts.require(conn)
        return conn.execute("""SELECT created_at,action,entity,object_id,result,
          before_data::text,after_data::text FROM audit_log WHERE owner_id=current_setting('finance.uid')::integer ORDER BY id DESC""").fetchall()


def export(numbers=None, period=None):
    """Формируем файл только из заново прочитанных строк владельца."""
    import reports

    with connect() as conn:
        accounts.require(conn, "export")
        items = _load(conn)[1]
        if period is not None:
            return reports.report_csv(*reports.summary(items, *period), *period)
        if numbers is not None:
            index = {item.id: item for item in items}
            if any(n not in index for n in numbers):
                raise PermissionError("Выбранные записи недоступны")
            items = [index[n] for n in numbers]
        return reports.transactions_csv(items)
