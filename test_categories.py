"""Архив и связанная история в отдельной схеме PostgreSQL."""

import json
from datetime import date
from hashlib import sha256
import psycopg
import accounts
import backups
import categories
import db
import operations
import reports
import transfers
from test_storage import DatabaseCase

today = date.today()


def archive(key):
    categories.change("archive", key, confirmed=True)


def restore(key):
    categories.change("unarchive", key, confirmed=True)


def create(name="Обучение"):
    return categories.change("category_create", name=name)


class ArchiveTests(DatabaseCase):
    def test_create_and_use(self):
        key = create()
        self.income()
        db.apply(db.read(), "save", key, 500, today)
        self.assertEqual(operations.balance(db.read()[1]), 29500)
        self.assertTrue(db.read()[0][key].personal)

    def test_archive(self):
        archive(self.food)
        self.assertIsNotNone(db.read()[0][self.food].archived_at)
        self.assertNotIn(self.food, categories.select(db.read()[0]))
        self.assertEqual(
            db.events()[0][1:5], ("archive", "categories", self.food, "Успех")
        )

    def test_restore(self):
        archive(self.food)
        restore(self.food)
        self.assertIsNone(db.read()[0][self.food].archived_at)
        self.assertEqual(db.events()[0][1], "unarchive")

    def test_repeated_archive(self):
        archive(self.food)
        stamp = db.read()[0][self.food].archived_at
        with self.assertRaisesRegex(ValueError, "уже"):
            archive(self.food)
        self.assertEqual(db.read()[0][self.food].archived_at, stamp)
        self.assertEqual(db.events()[0][4], "Отказ")

    def test_confirmation(self):
        with self.assertRaises(ValueError):
            categories.change("archive", self.food)
        archive(self.food)
        with self.assertRaises(ValueError):
            categories.change("unarchive", self.food)

    def test_current_budget(self):
        db.apply(db.read(), "add_budget", self.food, 2000, today)
        with self.assertRaisesRegex(ValueError, "бюджет"):
            archive(self.food)

    def test_future_budget(self):
        db.apply(db.read(), "add_budget", self.food, 2000, date(today.year + 1, 1, 1))
        with self.assertRaisesRegex(ValueError, "бюджет"):
            archive(self.food)

    def test_last_category(self):
        ids = list(categories.select(db.read()[0], kind="income"))
        for key in ids[:-1]:
            archive(key)
        with self.assertRaisesRegex(ValueError, "хотя бы"):
            archive(ids[-1])

    def test_conflict(self):
        key = create()
        archive(key)
        other = create("обучение")
        with self.assertRaisesRegex(ValueError, "названием"):
            restore(key)
        archive(other)
        restore(key)
        self.assertIn(key, categories.select(db.read()[0]))

    def test_restart(self):
        key = create()
        archive(key)
        stamp = db.read()[0][key].archived_at
        db.init()
        accounts.session.set(accounts.login("owner", self.password))
        self.assertEqual(db.read()[0][key].archived_at, stamp)

    def test_history(self):
        self.income()
        then = date(today.year - 1, 1, 1)
        db.apply(db.read(), "save", self.food, 350, then)
        db.apply(db.read(), "add_budget", self.food, 2000, then)
        original = db.events()
        csv = db.export()
        summary = reports.summary(db.read()[1], then, today)
        report = db.export(period=(then, today))
        archive(self.food)
        self.assertEqual(db.export(), csv)
        self.assertEqual(db.export(period=(then, today)), report)
        self.assertEqual(reports.summary(db.read()[1], then, today), summary)
        self.assertEqual(operations.balance(db.read()[1]), 29650)
        self.assertEqual(db.events()[1:], original)
        self.assertEqual(len(db.read()[2]), 1)

    def test_observer(self):
        accounts.provision("reader", self.password, "Читатель", "observer")
        accounts.session.set(accounts.login("reader", self.password))
        with self.assertRaises(PermissionError):
            archive(self.food)
        with self.assertRaises(PermissionError):
            create()
        self.assertIsNone(db.read()[0][self.food].archived_at)
        self.assertEqual(db.events()[0][4], "Отказ")

    def test_ownership(self):
        key = create()
        archive(self.food)
        accounts.register("other", self.password)
        accounts.session.set(accounts.login("other", self.password))
        self.assertNotIn(key, db.read()[0])
        self.assertIsNone(db.read()[0][self.food].archived_at)
        with self.assertRaises(ValueError):
            archive(key)
        self.assertNotEqual(create(), key)

    def test_filter(self):
        key = create()
        archive(key)
        self.assertEqual(
            list(categories.select(db.read()[0], "БУЧ", "archived", "expense")), [key]
        )
        self.assertFalse(categories.select(db.read()[0], "БУЧ", "active"))

    def test_new_records(self):
        self.income()
        archive(self.food)
        for action in ("save", "add_budget"):
            with self.assertRaisesRegex(ValueError, "архив"):
                db.apply(db.read(), action, self.food, 50, today)

    def test_import(self):
        self.income()
        archive(self.food)
        raw = "Дата;Тип;Категория;Сумма (₽);Комментарий\n2020-01-01;Расход;Продукты;200;Чек".encode()
        rows = transfers.import_csv("data.csv", raw, confirm=True, snapshot=db.read())
        self.assertIn("архив", rows[0]["Причина"])
        self.assertEqual(len(db.read()[1]), 1)

    def test_bulk(self):
        self.income()
        key = create()
        db.apply(db.read(), "save", key, 5, today)
        archive(self.food)
        state = db.read()
        row = transfers.bulk(state, [state[1][0].id], "bulk_category", self.food)
        self.assertIn("архив", row[0]["Причина"])
        self.assertEqual(db.read(), state)

    def test_sql_guard(self):
        archive(self.food)
        with self.assertRaises(psycopg.errors.CheckViolation), db.connect() as conn:
            accounts.require(conn, "write")
            conn.execute(
                "INSERT INTO transactions(category_id,amount,transaction_date) VALUES(%s,1,current_date)",
                (self.food,),
            )

    def test_backup_archive(self):
        key = create()
        self.income()
        db.apply(db.read(), "save", key, 100, today)
        archive(key)
        stamp = db.read()[0][key].archived_at
        copy = backups.create()
        restore(key)
        later = create("Путешествия")
        safety = backups.restore(copy, db.read(), confirmed=True)
        self.assertEqual(db.read()[0][key].archived_at, stamp)
        self.assertTrue(db.read()[0][later].archived_at)
        self.assertEqual(operations.balance(db.read()[1]), 29900)
        backups.restore(safety, db.read(), confirmed=True)
        self.assertIsNone(db.read()[0][later].archived_at)

    def test_legacy_copy(self):
        self.income()
        key = backups.create()
        data = json.loads(backups.verified_file(key))
        del data["categories"]
        data["version"] = 1
        raw = json.dumps(data).encode()
        with db.connect() as conn:
            conn.execute(
                "UPDATE finance_backups SET payload=%s,checksum=%s WHERE id=%s",
                (raw, sha256(raw).hexdigest(), key),
            )
        archive(self.food)
        backups.restore(key, db.read(), confirmed=True)
        self.assertIsNone(db.read()[0][self.food].archived_at)
