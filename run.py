"""Локальный запуск без Docker и ручной настройки таблиц."""

import os
import subprocess
import sys
from getpass import getpass
from pathlib import Path

import psycopg

import db


def setup():
    name = os.getenv("PGDATABASE", "finance")
    try:
        db.init()
    except psycopg.OperationalError:
        with db.connect("postgres") as conn:
            conn.autocommit = True
            if conn.execute(
                "SELECT 1 FROM pg_database WHERE datname=%s", (name,)
            ).fetchone():
                raise
            conn.execute(
                psycopg.sql.SQL("CREATE DATABASE {}").format(
                    psycopg.sql.Identifier(name)
                )
            )
        db.init()


if __name__ == "__main__":
    demo_mode = "--demo" in sys.argv
    if demo_mode:
        os.environ["PGDATABASE"] = "finance_demo"
    if not os.getenv("PGPASSWORD"):
        os.environ["PGPASSWORD"] = getpass(
            "Пароль PostgreSQL для " + os.getenv("PGUSER", "postgres") + ": "
        )
    try:
        setup()
        if demo_mode:
            from seed import seed

            seed()
    except psycopg.Error as error:
        print(
            "Проверьте службу PostgreSQL, порт, пользователя, пароль и право создания базы."
        )
        sys.exit(str(error))
    print("База готова. Для выхода нажмите Ctrl+C.")
    sys.exit(
        subprocess.call(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                "app.py",
                "--server.address=127.0.0.1",
                "--server.port=8502" if demo_mode else "--server.port=8501",
                "--browser.gatherUsageStats=false",
            ],
            cwd=Path(__file__).parent,
        )
    )
