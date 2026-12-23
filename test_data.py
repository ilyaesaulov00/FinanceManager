"""Интеграционные тесты на изолированной схеме PostgreSQL."""

import json
from datetime import date
from pathlib import Path

import accounts
import backups
import db
from test_storage import DatabaseCase
from transfers import bulk, import_csv

samples = Path(__file__).parent / "examples"
good = (samples / "valid.csv").read_bytes()
mixed = (samples / "mixed.csv").read_bytes()


class DataTests(DatabaseCase):
    def load(self, data=good):
        return import_csv("data.csv", data, confirm=True, snapshot=db.read())

    def test_preview(self):
        rows = import_csv("data.csv", good)
        self.assertEqual(len(rows), 3)
        self.assertFalse(db.read()[1])
        self.assertFalse(db.events())

    def test_valid(self):
        self.assertFalse(any(r["Причина"] for r in self.load()))
        self.assertEqual(len(db.read()[1]), 3)

    def test_format(self):
        for name, data in [
            ("bad.json", good),
            ("bad.csv", b"header"),
            ("a.csv", b"\xff"),
        ]:
            with self.assertRaises(ValueError):
                import_csv(name, data)
        self.assertFalse(db.read()[1])

    def test_required(self):
        rows = self.load(mixed)
        self.assertEqual(rows[5]["Строка"], 7)
        self.assertIn("Не заполнено", rows[5]["Причина"])
        self.assertEqual(len(db.read()[1]), 3)

    def test_duplicate(self):
        self.load()
        self.assertTrue(all("Дубликат" in r["Причина"] for r in self.load()))
        self.assertEqual(len(db.read()[1]), 3)

    def test_invalid_rows(self):
        rows = self.load(mixed)
        self.assertIn("Дубликат", rows[3]["Причина"])
        self.assertIn("дата", rows[4]["Причина"])
        self.assertIn("Недостаточно", rows[6]["Причина"])
        self.assertIn("Тип", rows[7]["Причина"])

    def test_bulk_category(self):
        self.load()
        state = db.read()
        target = next(k for k, c in state[0].items() if c.name == "Транспорт")
        ids = [t.id for t in state[1][:2]]
        self.assertFalse(
            any(r["Причина"] for r in bulk(state, ids, "bulk_category", target))
        )
        self.assertEqual([t.category.name for t in db.read()[1][:2]], ["Транспорт"] * 2)
        self.assertEqual([e[1] for e in db.events()[:2]], ["bulk_category"] * 2)
        self.load()
        self.assertEqual(len(db.read()[1]), 3)

    def test_bad_category(self):
        self.income()
        state = db.read()
        self.assertIn(
            "тип",
            bulk(state, [state[1][0].id], "bulk_category", self.food)[0]["Причина"],
        )
        self.assertEqual(db.read(), state)
        self.assertEqual(db.events()[0][4], "Отказ")

    def test_delete_partial(self):
        self.load()
        state = db.read()
        ids = [t.id for t in state[1]]
        rows = bulk(state, [ids[2], *ids[:2]], "bulk_delete")
        self.assertIn("Недостаточно", rows[0]["Причина"])
        self.assertEqual(len(db.read()[1]), 1)
        self.assertEqual([e[4] for e in db.events()[:3]], ["Успех", "Успех", "Отказ"])

    def test_readonly(self):
        state = db.read()
        accounts.provision("reader", self.password, "Читатель", "observer")
        accounts.session.set(accounts.login("reader", self.password))
        with self.assertRaises(PermissionError):
            bulk(state, [1], "bulk_delete")
        with self.assertRaises(PermissionError):
            self.load()
        with self.assertRaises(PermissionError):
            backups.create()

    def test_copy(self):
        self.load()
        key = backups.create()
        self.assertEqual(len(json.loads(backups.verified_file(key))["items"]), 3)
        self.assertEqual(backups.listing()[0][0], key)

    def test_restore(self):
        self.load()
        db.apply(db.read(), "add_budget", self.food, 5000, date.today())
        db.apply(db.read(), "create", note="Учёба", amount=8000)
        db.apply(db.read(), "reserve", amount=1000)
        before = db.read()
        key = backups.create()
        self.income()
        changed = db.read()
        safety = backups.restore(key, changed, confirmed=True)
        self.assertEqual(before, db.read())
        self.assertTrue(backups.listing()[0][2])
        backups.restore(safety, db.read(), confirmed=True)
        self.assertEqual(changed, db.read())

    def test_restore_one_event(self):
        self.load()
        db.apply(db.read(), "add_budget", self.food, 5000, date.today())
        db.apply(db.read(), "create", note="Учёба", amount=8000)
        key = backups.create()
        self.income()
        previous = db.events()
        backups.restore(key, db.read(), confirmed=True)
        events = db.events()
        self.assertEqual(events[1:], previous)
        self.assertEqual(events[0][1:5], ("restore", "backup", key, "Успех"))
        db.apply(db.read(), "reserve", amount=100)
        self.assertEqual(db.events()[0][1:3], ("reserve", "goals"))

    def test_corrupt(self):
        self.income()
        key = backups.create()
        with db.connect() as conn:
            conn.execute(
                "UPDATE finance_backups SET payload=%s WHERE id=%s", (b"bad", key)
            )
        state = db.read()
        with self.assertRaises(ValueError):
            backups.restore(key, state, confirmed=True)
        self.assertEqual(db.read(), state)

    def test_cross_user(self):
        self.income()
        number = db.read()[1][0].id
        key = backups.create()
        accounts.register("second", self.password)
        accounts.session.set(accounts.login("second", self.password))
        self.assertFalse(backups.listing())
        with self.assertRaises(ValueError):
            backups.restore(key, db.read(), confirmed=True)
        self.assertIn(
            "не найдена", bulk(db.read(), [number], "bulk_delete")[0]["Причина"]
        )
        accounts.session.set(self.token)
        self.assertEqual(len(db.read()[1]), 1)

    def test_no_confirmation(self):
        key = backups.create()
        with self.assertRaises(ValueError):
            backups.restore(key, db.read())

    def test_stale(self):
        state = db.read()
        self.income()
        with self.assertRaises(ValueError):
            import_csv("data.csv", good, confirm=True, snapshot=state)

    def test_import_respects_reserve(self):
        self.income()
        db.apply(db.read(), "create", note="Учёба", amount=30000)
        db.apply(db.read(), "reserve", amount=30000)
        raw = b"\n".join([good.splitlines()[0], good.splitlines()[2]])
        self.assertIn("Недостаточно", self.load(raw)[0]["Причина"])
        self.assertEqual(len(db.read()[1]), 1)

    def test_restore_rollback(self):
        import psycopg

        self.load()
        key = backups.create()
        self.income()
        current = db.read()
        with db.connect() as conn:
            conn.execute("""CREATE FUNCTION abort_insert() RETURNS trigger LANGUAGE plpgsql
             AS $$ BEGIN RAISE EXCEPTION 'test'; END; $$""")
            conn.execute(
                "CREATE TRIGGER interrupt BEFORE INSERT ON transactions FOR EACH ROW EXECUTE FUNCTION abort_insert()"
            )
        previous = db.events()
        with self.assertRaises(psycopg.errors.RaiseException):
            backups.restore(key, current, confirmed=True)
        self.assertEqual(db.events(), previous)
        self.assertEqual(db.read(), current)
        self.assertEqual(len(backups.listing()), 1)

    def test_choose_another_copy(self):
        from streamlit.testing.v1 import AppTest

        self.income()
        valid = backups.create()
        broken = backups.create()
        with db.connect() as conn:
            conn.execute("UPDATE finance_backups SET payload=%s WHERE id=%s", (b"bad", broken))
        app = AppTest.from_string("""
import accounts, data_views, db, streamlit as st
accounts.session.set(st.session_state["token"])
data_views.copies(db.read())
""")
        app.session_state["token"] = self.token
        app.run(timeout=15)
        self.assertFalse(app.exception)
        self.assertIn("Выберите другую копию", app.error[0].value)
        self.assertEqual(app.selectbox[0].value, broken)
        self.assertFalse(app.checkbox)
        self.assertFalse(app.get("download_button"))
        self.assertEqual([b.label for b in app.button], ["Создать копию"])
        app.selectbox[0].select(valid).run(timeout=15)
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual(app.selectbox[0].value, valid)
        self.assertTrue(app.get("download_button"))
        self.assertTrue(app.button[-1].disabled)
        self.assertEqual(len(backups.listing()), 2)
