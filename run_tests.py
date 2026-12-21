"""Полный набор тестов. Подключение только к выделенной тестовой БД."""

import os
import unittest
from getpass import getpass

import db

if __name__ == "__main__":
    os.environ["PGDATABASE"] = "finance_tests"
    os.environ["FINANCE_TEST_DB"] = "1"
    if not os.getenv("PGPASSWORD"):
        os.environ["PGPASSWORD"] = getpass("Пароль PostgreSQL для тестов: ")
    with db.connect("postgres") as conn:
        conn.autocommit = True
        if not conn.execute(
            "SELECT 1 FROM pg_database WHERE datname='finance_tests'"
        ).fetchone():
            conn.execute("CREATE DATABASE finance_tests")
    suite = unittest.defaultTestLoader.discover(".")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
