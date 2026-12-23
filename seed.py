"""Данные для демонстрации в отдельной базе finance_demo."""

from datetime import date

import db

PURCHASES = [
    ("Продукты", 1250, "Супермаркет"),
    ("Транспорт", 150, "Метро"),
    ("Жильё", 12000, "Аренда"),
    ("Развлечения", 700, "Кино"),
    ("Продукты", 850, "Рынок"),
    ("Транспорт", 550, "Такси"),
    ("Техника", 2100, "Аксессуары"),
    ("Продукты", 450, "Пекарня"),
    ("Развлечения", 400, "Подписка"),
]


def seed():
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(284109)")
        conn.execute("SELECT set_config('finance.uid', min(id)::text,true) FROM users")
        if conn.info.dbname != "finance_demo":
            raise ValueError("Разрешена только база finance_demo")
        if conn.execute(
            "SELECT EXISTS(SELECT FROM transactions) OR EXISTS(SELECT FROM audit_log) OR EXISTS(SELECT FROM goals) OR EXISTS(SELECT FROM budgets)"
        ).fetchone()[0]:
            return
        ids = {
            name: i
            for i, name in conn.execute(
                "SELECT id,name FROM categories WHERE owner_id IS NULL"
            )
        }
        today = date.today()
        rows = []
        for offset in range(3, -1, -1):
            year, month = divmod(today.year * 12 + today.month - 1 - offset, 12)
            entries = [("Зарплата", 35000 + offset * 1000, "Зарплата"), *PURCHASES]
            for i, (category, amount, note) in enumerate(entries):
                day = min(1 + 2 * i, today.day if offset == 0 else 28)
                rows.append(
                    (
                        ids[category],
                        amount + i * offset * 10,
                        date(year, month + 1, day),
                        note,
                    )
                )
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO transactions(category_id,amount,transaction_date,description) VALUES (%s,%s,%s,%s)",
                rows,
            )
