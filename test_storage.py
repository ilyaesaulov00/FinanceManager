"""Проверки на временной схеме PostgreSQL. Запуск через python test_storage.py."""

import os
from pathlib import Path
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
class IsolatedSchema(unittest.TestCase):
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


class MigrationTests(IsolatedSchema):
    def test_pre_accounts_upgrade(self):
        fixture = Path(__file__).parent / "tests" / "fixtures" / "pre_accounts.sql"
        with db.connect() as conn:
            conn.execute(fixture.read_text(encoding="utf-8"))
            conn.execute("""INSERT INTO transactions(category_id,amount,transaction_date)
                SELECT id,30000,current_date FROM categories WHERE name='Зарплата'""")
            conn.execute("""INSERT INTO budgets(category_id,period,limit_amount)
                SELECT id,date_trunc('month',current_date),15000 FROM categories WHERE name='Продукты'""")
            conn.execute("INSERT INTO goals VALUES(1,'Ноутбук',35000,10000)")
            conn.execute("UPDATE goals SET reserved_amount=12000")
            conn.execute("UPDATE goals SET reserved_amount=10000")

        password = uuid4().hex
        db.init(("owner", password, "Владелец"))
        db.init()
        token = accounts.login("owner", password)
        self.addCleanup(accounts.session.reset, accounts.session.set(token))
        _, items, limits, goal = db.read()
        self.assertEqual([item.amount for item in items], [30000])
        self.assertEqual([limit.limit for limit in limits], [15000])
        self.assertEqual((goal.name, goal.target, goal.reserved), ("Ноутбук", 35000, 10000))
        self.assertEqual([e[1] for e in reversed(db.events())],
                         ["INSERT", "INSERT", "create", "reserve", "release"])
        accounts.register("second", password)
        accounts.session.set(accounts.login("second", password))
        self.assertEqual(db.read()[1:], ([], [], None))
        self.assertEqual(db.events(), [])


class DatabaseCase(IsolatedSchema):
    def setUp(self):
        super().setUp()
        self.password = uuid4().hex
        db.init(("owner", self.password, "Владелец"))
        self.token = accounts.login("owner", self.password)
        self.addCleanup(accounts.session.reset, accounts.session.set(self.token))
        cats = db.read()[0]
        self.food = next(i for i, c in cats.items() if c.name == "Продукты")
        self.salary = next(i for i, c in cats.items() if c.name == "Зарплата")

    def income(self):
        db.apply(db.read(), "save", self.salary, 30000, today, "Аванс")


class AccessTests(DatabaseCase):
    def second(self, role="user"):
        uid = accounts.provision("second", self.password, "Участник", role)
        accounts.session.set(accounts.login("second", self.password))
        return uid

    def test_login(self):
        self.assertEqual(accounts.me().role, "admin")
        self.assertEqual(accounts.me().login, "owner")

    def test_wrong_password(self):
        with self.assertRaises(ValueError):
            accounts.login("owner", uuid4().hex)

    def test_registration(self):
        accounts.register("newbie", self.password)
        accounts.session.set(accounts.login("NEWBIE", self.password))
        self.assertEqual(accounts.me().role, "user")

    def test_unique(self):
        with self.assertRaises(ValueError):
            accounts.register(" OWNER ", self.password)

    def test_hash(self):
        accounts.register("second", self.password)
        with db.connect() as conn:
            values = conn.execute("SELECT password_hash FROM users").fetchall()
        self.assertNotEqual(values[0], values[1])
        self.assertTrue(all(self.password != r[0] for r in values))

    def test_logout(self):
        accounts.logout()
        accounts.session.set(self.token)
        with self.assertRaises(PermissionError):
            db.read()

    def test_password(self):
        new = uuid4().hex
        accounts.change_password(self.password, new)
        with self.assertRaises(PermissionError):
            accounts.me()
        with self.assertRaises(ValueError):
            accounts.login("owner", self.password)
        self.assertTrue(accounts.login("owner", new))

    def test_profile(self):
        accounts.profile("Новое имя")
        db.init()
        self.assertEqual(accounts.me().name, "Новое имя")

    def test_last_admin(self):
        for role, blocked in [("admin", True), ("user", False), ("observer", False)]:
            with self.assertRaises(ValueError):
                accounts.manage(accounts.me().id, role, blocked)

    def test_lock(self):
        uid = self.second()
        old = accounts.session.get()
        accounts.session.set(self.token)
        accounts.manage(uid, "user", True)
        with self.assertRaises(ValueError):
            accounts.login("second", self.password)
        accounts.session.set(old)
        with self.assertRaises(PermissionError):
            db.read()
        accounts.session.set(self.token)
        accounts.manage(uid, "user", False)
        self.assertTrue(accounts.login("second", self.password))

    def test_admin_only(self):
        uid = self.second()
        with self.assertRaises(PermissionError):
            accounts.manage(uid, "admin", False)
        with self.assertRaises(PermissionError):
            accounts.directory()
        with self.assertRaises(PermissionError):
            accounts.activity(1)

    def test_role_change(self):
        uid = self.second()
        old = accounts.session.get()
        accounts.session.set(self.token)
        accounts.manage(uid, "observer", False)
        accounts.session.set(old)
        with self.assertRaises(PermissionError):
            db.read()
        accounts.session.set(accounts.login("second", self.password))
        self.assertEqual(accounts.me().role, "observer")
        self.assertEqual(accounts.inbox()[0][1], "Роль")

    def test_observer(self):
        self.second("observer")
        snapshot = db.read()
        for action in ("save", "delete", "create", "add_budget", "reserve", "buy"):
            with self.assertRaises(PermissionError):
                db.apply(snapshot, action, self.salary, 100, today)
        with self.assertRaises(PermissionError):
            db.export()
        with self.assertRaises(PermissionError):
            db.export(period=(today, today))

    def test_read_and_create(self):
        self.income()
        self.second()
        self.assertFalse(db.read()[1])
        self.assertFalse(db.events())
        db.apply(db.read(), "save", self.salary, 120, today)
        self.assertEqual(balance(db.read()[1]), 120)
        accounts.session.set(self.token)
        self.assertEqual(balance(db.read()[1]), 30000)

    def test_foreign_changes(self):
        self.income()
        number = db.read()[1][0].id
        self.second()
        for action in ("delete", "save"):
            with self.assertRaises(ValueError):
                db.apply(db.read(), action, self.salary, 10, today, number=number)
        accounts.session.set(self.token)
        self.assertEqual(balance(db.read()[1]), 30000)

    def test_foreign_export(self):
        self.income()
        number = db.read()[1][0].id
        self.second()
        with self.assertRaises(PermissionError):
            db.export(numbers=[number])
        self.assertNotIn("Аванс", db.export().decode())
        self.assertNotIn("30000", db.export(period=(today, today)).decode())

    def test_independent_limits_and_goals(self):
        for amount in (100, 200):
            if amount == 200:
                self.second()
            db.apply(db.read(), "add_budget", self.food, amount, today)
            db.apply(db.read(), "create", amount=amount, note="Покупка")
        accounts.session.set(self.token)
        self.assertEqual(db.read()[2][0].limit, 100)
        self.assertEqual(db.read()[3].target, 100)

    def test_inbox(self):
        self.income()
        db.apply(db.read(), "add_budget", self.food, 100, today)
        db.apply(db.read(), "create", amount=100, note="Покупка")
        db.apply(db.read(), "reserve", amount=100)
        msgs = accounts.inbox()
        self.assertEqual(
            {r[1] for r in msgs}, {"Профиль", "Бюджет", "Цель", "Накопления"}
        )
        accounts.mark_read(msgs[0][0])
        self.assertEqual(sum(r[4] is None for r in accounts.inbox()), 3)
        accounts.mark_read()
        db.init()
        self.assertTrue(all(r[4] for r in accounts.inbox()))

    def test_foreign_notification(self):
        msg = accounts.inbox()[0][0]
        self.second()
        with self.assertRaises(ValueError):
            accounts.mark_read(msg)
        accounts.mark_read()
        accounts.session.set(self.token)
        self.assertIsNone(accounts.inbox()[0][4])

    def test_admin_metadata(self):
        uid = self.second()
        self.income()
        accounts.session.set(self.token)
        self.assertEqual(db.read()[1], [])
        self.assertTrue(any("INSERT" in row[3] for row in accounts.activity(uid)))
        self.assertNotIn("Аванс", str(accounts.activity(uid)))


class StorageTests(DatabaseCase):
    def test_reserve_filter(self):
        import views
        from unittest.mock import MagicMock

        self.income()
        db.apply(db.read(), "create", amount=1000, note="Цель")
        db.apply(db.read(), "reserve", amount=100)
        with self.assertRaises(ValueError):
            db.apply(db.read(), "reserve", amount=1001)
        events = db.events()
        for result in ("Успех", "Отказ"):
            with self.subTest(result=result), patch.object(views, "st") as ui:
                filters = [MagicMock() for _ in range(3)]
                for col, value in zip(filters, ("Цель", "Пополнение", result)):
                    col.selectbox.return_value = value
                ui.columns.return_value = filters
                views.audit(events, db.read()[0])
                markup = ui.html.call_args.args[0]
                self.assertEqual(markup.count('class="eventrow"'), 1)
                self.assertIn("Успешно" if result == "Успех" else "Отклонено", markup)
                self.assertIn("пополнение", markup.lower())
                self.assertNotIn("owner_id", markup)
                self.assertNotIn("Причина не записана", markup)
                ui.json.assert_not_called()

    def test_goal_audit(self):
        self.income()
        db.apply(db.read(), "create", amount=1000, note="Цель")
        with self.assertRaises(ValueError):
            db.apply(db.read(), "reserve", amount=1001)
        db.apply(db.read(), "reserve", amount=1000)
        db.apply(db.read(), "release", amount=250)
        db.apply(db.read(), "reserve", amount=250)
        db.apply(db.read(), "buy", self.food, day=today)
        db.apply(db.read(), "create", amount=500, note="Вторая цель")
        db.apply(db.read(), "cancel")
        events = list(reversed(db.events()))
        self.assertEqual([(e[1], e[4]) for e in events if e[2] == "goals"], [
            ("create", "Успех"), ("reserve", "Отказ"), ("reserve", "Успех"),
            ("release", "Успех"), ("reserve", "Успех"), ("buy", "Успех"),
            ("create", "Успех"), ("cancel", "Успех")])
        self.assertEqual([e[1] for e in events if e[2] == "transactions"], ["INSERT", "INSERT"])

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
