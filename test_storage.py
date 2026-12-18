"""Проверки на временной схеме PostgreSQL. Запуск через python test_storage.py."""

import os
import unittest
from datetime import date
from getpass import getpass
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql

import budgets
import accounts
import db
from operations import balance, find, search

today = date.today()


@unittest.skipUnless(
    __name__ == "__main__" or os.getenv("FINANCE_TEST_DB") == "1",
    "Запустите python test_storage.py",
)
class StorageTests(unittest.TestCase):
    def setUp(self):
        real_connect = db.connect
        schema = sql.Identifier("test_" + uuid4().hex)
        with real_connect() as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))

        def cleanup():
            with real_connect() as conn:
                conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

        def isolated():
            conn = real_connect()
            conn.execute(sql.SQL("SET search_path TO {}").format(schema))
            conn.commit()
            return conn

        self.addCleanup(cleanup)
        self.enterContext(patch.object(db, "connect", isolated))
        self.password = uuid4().hex
        db.init(("owner", self.password, "Владелец"))
        self.token = accounts.login("owner", self.password)
        self.addCleanup(accounts.session.reset, accounts.session.set(self.token))
        cats = db.read()[0]
        self.food = next(i for i, c in cats.items() if c.name == "Продукты")
        self.salary = next(i for i, c in cats.items() if c.name == "Зарплата")

    def income(self):
        db.apply(db.read(), "save", self.salary, 30000, today, "Аванс")

    def test_seed(self):
        with db.connect() as conn:
            before = conn.execute("SELECT last_value FROM categories_id_seq").fetchone()
        db.init()
        with db.connect() as conn:
            self.assertEqual(
                before,
                conn.execute("SELECT last_value FROM categories_id_seq").fetchone(),
            )
        self.assertEqual(len(db.read()[0]), 9)

    def test_transactions(self):
        self.income()
        state = db.read()
        item = search(state[1], "авАНС", "income", today, today)[0]
        db.apply(state, "save", self.salary, 20000, today, number=item.id)
        self.assertEqual(find(db.read()[1], item.id).amount, 20000)
        db.apply(db.read(), "delete", number=item.id)
        self.assertEqual(db.read()[1], [])
        with self.assertRaises(ValueError):
            db.apply(db.read(), "delete", number=item.id)

    def test_limits(self):
        db.apply(db.read(), "add_budget", self.food, 100, today)
        state = db.read()
        with self.assertRaises(ValueError):
            db.apply(state, "add_budget", self.food, 200, today)
        self.assertEqual(budgets.search(db.read()[2], "ПРОД", today)[0].limit, 100)
        db.apply(state, "budget", self.food, 200, today)
        self.assertEqual(
            budgets.find(db.read()[2], state[0][self.food], today).limit, 200
        )
        db.apply(db.read(), "delete_budget", self.food, day=today)
        self.assertFalse(db.read()[2])
        with self.assertRaises(ValueError):
            db.apply(db.read(), "budget", self.food, 10, today)

    def test_duplicate(self):
        self.income()
        with self.assertRaises(ValueError):
            self.income()
        self.assertEqual(balance(db.read()[1]), 30000)
        db.apply(
            db.read(), "save", self.salary, 30000, today, "Аванс", confirm_repeat=True
        )
        self.assertEqual(balance(db.read()[1]), 60000)

    def test_constraints(self):
        self.income()
        with (
            self.assertRaises(psycopg.errors.ForeignKeyViolation),
            db.connect() as conn,
        ):
            conn.execute("DELETE FROM categories WHERE id=%s", (self.salary,))
        with self.assertRaises(ValueError):
            db.apply(db.read(), "save", -1, 1, today)
        self.assertEqual(balance(db.read()[1]), 30000)

    def test_stale(self):
        old = db.read()
        self.income()
        with self.assertRaises(ValueError):
            db.apply(old, "create", amount=100, note="Цель")
        self.assertIsNone(db.read()[3])

    def test_rollback(self):
        self.income()
        db.apply(db.read(), "create", amount=10000, note="Цель")
        db.apply(db.read(), "reserve", amount=10000)
        state = db.read()
        with self.assertRaises(ValueError):
            db.apply(state, "save", self.food, 21000, today)
        with db.connect() as conn:
            conn.execute("""CREATE FUNCTION abort_purchase() RETURNS trigger LANGUAGE plpgsql
             AS $$ BEGIN RAISE EXCEPTION 'rollback'; END; $$""")
            conn.execute(
                "CREATE TRIGGER stop_delete BEFORE DELETE ON goals FOR EACH ROW EXECUTE FUNCTION abort_purchase()"
            )
        with self.assertRaises(psycopg.errors.RaiseException):
            db.apply(state, "buy", self.food, day=today)
        self.assertEqual(db.read(), state)

    def test_audit_and_totals(self):
        from reports import summary

        self.income()
        db.apply(db.read(), "save", self.food, 100, today, "Кафе")
        item = next(t for t in db.read()[1] if not t.category.is_income())
        db.apply(db.read(), "save", self.food, 150, today, "Кафе", number=item.id)
        event = db.events()[0]
        self.assertEqual(event[1:5], ("UPDATE", "transactions", item.id, "Успех"))
        self.assertIn("100.00", event[5])
        self.assertIn("150.00", event[6])
        self.assertEqual(summary(db.read()[1], today, today)[0]["Разница"], 29850)
        db.apply(db.read(), "delete", number=item.id)
        db.init()
        self.assertEqual(db.events()[0][1], "DELETE")
        self.assertEqual(len(db.events()), 4)
        self.assertEqual(summary(db.read()[1], today, today)[0]["Разница"], 30000)

    def test_rejected_action(self):
        with self.assertRaises(ValueError):
            db.apply(db.read(), "save", self.food, 100, today)
        self.assertEqual(db.events()[0][4], "Отказ")
        self.assertEqual(db.read()[1], [])


if __name__ == "__main__":
    if not os.getenv("PGPASSWORD"):
        os.environ["PGPASSWORD"] = getpass("Пароль PostgreSQL: ")
    unittest.main(verbosity=2)
