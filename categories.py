"""Жизненный цикл категории в личном бюджете."""

from datetime import date
from psycopg.types.json import Jsonb
import accounts
import db
from models import Category

ACTIONS = {
    "category_create": "Создание категории",
    "archive": "Архивирование",
    "unarchive": "Возврат из архива",
}


def select(cats, query="", status="active", kind=None):
    text = query.strip().casefold()
    return {
        i: c
        for i, c in cats.items()
        if text in c.name.casefold()
        and (kind is None or c.kind == kind)
        and (status == "all" or (status == "archived") == bool(c.archived_at))
    }


def check_name(cats, category):
    if any(
        c.name.casefold() == category.name.casefold() for c in select(cats).values()
    ):
        raise ValueError(
            "Активная категория с таким названием уже есть. Сначала архивируйте её или выберите другое название."
        )


def change(action, number=None, *, name="", kind="expense", confirmed=False):
    if action not in ACTIONS:
        raise ValueError("Неизвестное действие")
    if number is not None and (type(number) is not int or not 0 < number <= 2147483647):
        raise ValueError("Некорректный номер категории")
    error = None
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(284109)")
        user = accounts.require(conn)
        cats, _, limits, _ = db._load(conn)
        cat = cats.get(number)
        info = {}
        try:
            accounts.require(conn, "write")
            if action == "category_create":
                cat = Category(name, kind)
                if (
                    cat.name.startswith(("=", "+", "-", "@"))
                    or not cat.name.isprintable()
                ):
                    raise ValueError(
                        "Используйте обычный текст без управляющих символов и формул"
                    )
                check_name(cats, cat)
                number = conn.execute(
                    "INSERT INTO categories(name,type,owner_id) VALUES(%s,%s,%s) RETURNING id",
                    (cat.name, cat.kind, user.id),
                ).fetchone()[0]
            else:
                if not cat:
                    raise ValueError("Категория не найдена")
                if confirmed is not True:
                    raise ValueError("Подтвердите действие")
                if action == "archive":
                    if cat.archived_at:
                        raise ValueError("Категория уже в архиве")
                    if len(select(cats, kind=cat.kind)) <= 1:
                        raise ValueError(
                            "Нужна хотя бы одна активная категория каждого типа"
                        )
                    month = date.today().replace(day=1)
                    if any(
                        b.category.id == number and b.period >= month for b in limits
                    ):
                        raise ValueError(
                            "У категории есть текущий или будущий бюджет. Сначала снимите лимит."
                        )
                    conn.execute(
                        "INSERT INTO category_archive(owner_id,category_id) VALUES(%s,%s)",
                        (user.id, number),
                    )
                else:
                    if not cat.archived_at:
                        raise ValueError("Категория уже активна")
                    check_name(cats, cat)
                    conn.execute(
                        "DELETE FROM category_archive WHERE owner_id=%s AND category_id=%s",
                        (user.id, number),
                    )
        except (ValueError, PermissionError) as exc:
            error = exc
            info["Причина"] = str(exc)
        if cat:
            info["name"] = cat.name
        conn.execute(
            """INSERT INTO audit_log(owner_id,entity,object_id,action,result,after_data)
            VALUES(%s,'categories',%s,%s,%s,%s)""",
            (user.id, number, action, "Отказ" if error else "Успех", Jsonb(info)),
        )
        if not error:
            accounts.notify(
                conn, user.id, "Категории", f"{ACTIONS[action]} · {cat.name}"
            )
    if error:
        raise error
    return number
