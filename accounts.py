"""Проверка сессии и полномочий на стороне Python при каждом запросе."""

import hashlib
import hmac
import re
import secrets
from contextvars import ContextVar
from dataclasses import dataclass

import psycopg

import db

ROLES = {"admin": "Администратор", "user": "Пользователь", "observer": "Наблюдатель"}
session = ContextVar("current_session", default="")
ROUNDS = 600000


@dataclass(frozen=True)
class Account:
    id: int
    login: str
    name: str
    role: str


def normalize(login):
    value = login.strip().lower()
    if not re.fullmatch(r"[a-zа-яё0-9_.-]{3,32}", value):
        raise ValueError(
            "Логин от 3 до 32 символов. Используйте буквы, цифры, точку, дефис или подчёркивание"
        )
    return value


def display(value):
    if not 1 <= len(value.strip()) <= 80:
        raise ValueError("Имя должно содержать от 1 до 80 символов")
    return value.strip()


def derive(password, salt, rounds):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), rounds
    ).hex()


def password_hash(password):
    if not 8 <= len(password) <= 128 or not password.strip():
        raise ValueError("Пароль должен содержать от 8 до 128 символов")
    salt = secrets.token_hex(16)
    return f"{ROUNDS}:{salt}:{derive(password, salt, ROUNDS)}"


def matches(password, stored):
    count, salt, expected = stored.split(":")
    return hmac.compare_digest(expected, derive(password, salt, int(count)))


def log(conn, actor, target, event):
    conn.execute(
        "INSERT INTO activity(actor,subject,event) VALUES(%s,%s,%s)",
        (actor, target, event),
    )


def notify(conn, uid, kind, message):
    conn.execute(
        "INSERT INTO notifications(user_id,kind,message) VALUES(%s,%s,%s)",
        (uid, kind, message),
    )


def _create(conn, login, password, name, role, actor=None):
    login = normalize(login)
    try:
        uid = conn.execute(
            """INSERT INTO users(login,display_name,password_hash,role)
            VALUES(%s,%s,%s,%s) RETURNING id""",
            (login, display(name or login), password_hash(password), role),
        ).fetchone()[0]
    except psycopg.errors.UniqueViolation:
        raise ValueError("Логин уже занят") from None
    notify(conn, uid, "Профиль", "Аккаунт создан. Ваша роль — " + ROLES[role])
    log(conn, actor or uid, uid, "Создание аккаунта")
    return uid


def register(login, password, name=""):
    with db.connect() as conn:
        return _create(conn, login, password, name, "user")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def login(login, password):
    with db.connect() as conn:
        row = conn.execute(
            "SELECT id,password_hash,blocked FROM users WHERE login=%s FOR UPDATE",
            (normalize(login),),
        ).fetchone()
        if not row or not matches(password, row[1]):
            raise ValueError("Проверьте логин и пароль")
        if row[2]:
            raise ValueError("Аккаунт заблокирован. Обратитесь к администратору")
        token = secrets.token_urlsafe(32)
        conn.execute("DELETE FROM sessions WHERE expires_at<=now()")
        conn.execute(
            "INSERT INTO sessions VALUES (%s,%s,now()+interval '8 hours')",
            (digest(token), row[0]),
        )
        conn.execute("UPDATE users SET last_login=now() WHERE id=%s", (row[0],))
        log(conn, row[0], row[0], "Вход")
        return token


def require(conn, right="read"):
    # Сначала блокируем строку пользователя, затем заново проверяем сессию.
    key = digest(session.get())
    row = conn.execute(
        """SELECT id,login,display_name,role FROM users
      WHERE id=(SELECT user_id FROM sessions WHERE digest=%s) AND NOT blocked FOR SHARE""",
        (key,),
    ).fetchone()
    if (
        not row
        or not conn.execute(
            "SELECT 1 FROM sessions WHERE digest=%s AND expires_at>now()", (key,)
        ).fetchone()
    ):
        raise PermissionError("Войдите снова")
    account = Account(*row)
    if (
        right not in {"read", "write", "export", "admin"}
        or (right == "admin" and account.role != "admin")
        or (right in ("write", "export") and account.role == "observer")
    ):
        raise PermissionError("Недостаточно прав")
    conn.execute("SELECT set_config('finance.uid',%s,true)", (str(account.id),))
    return account


def me():
    with db.connect() as conn:
        return require(conn)


def logout():
    with db.connect() as conn:
        row = conn.execute(
            "DELETE FROM sessions WHERE digest=%s RETURNING user_id",
            (digest(session.get()),),
        ).fetchone()
        if row:
            log(conn, row[0], row[0], "Выход")
    session.set("")


def profile(name):
    with db.connect() as conn:
        uid = require(conn).id
        conn.execute(
            "UPDATE users SET display_name=%s WHERE id=%s", (display(name), uid)
        )
        log(conn, uid, uid, "Изменение профиля")


def change_password(old, new):
    with db.connect() as conn:
        uid = require(conn).id
        stored = conn.execute(
            "SELECT password_hash FROM users WHERE id=%s FOR UPDATE", (uid,)
        ).fetchone()[0]
        if not matches(old, stored):
            raise ValueError("Текущий пароль неверен")
        if old == new:
            raise ValueError("Укажите другой пароль")
        conn.execute(
            "UPDATE users SET password_hash=%s WHERE id=%s", (password_hash(new), uid)
        )
        conn.execute("DELETE FROM sessions WHERE user_id=%s", (uid,))
        notify(
            conn, uid, "Безопасность", "Пароль изменён. Все прежние сеансы завершены."
        )
        log(conn, uid, uid, "Смена пароля")


def manage(target, role, blocked):
    with db.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(284110)")
        actor = require(conn, "admin")
        if role not in ROLES or type(blocked) is not bool:
            raise ValueError("Недопустимые параметры доступа")
        old = conn.execute(
            "SELECT role,blocked FROM users WHERE id=%s FOR UPDATE", (target,)
        ).fetchone()
        if not old:
            raise ValueError("Аккаунт не найден")
        if old == ("admin", False) and (blocked or role != "admin"):
            if not conn.execute(
                "SELECT 1 FROM users WHERE role='admin' AND NOT blocked AND id<>%s",
                (target,),
            ).fetchone():
                raise ValueError("Должен остаться хотя бы один активный администратор")
        if old == (role, blocked):
            raise ValueError("Права не изменились")
        conn.execute(
            "UPDATE users SET role=%s,blocked=%s WHERE id=%s", (role, blocked, target)
        )
        conn.execute("DELETE FROM sessions WHERE user_id=%s", (target,))
        if old[0] != role:
            message = f"Роль изменена с «{ROLES[old[0]]}» на «{ROLES[role]}»"
            notify(conn, target, "Роль", message)
            log(conn, actor.id, target, message)
        if old[1] != blocked:
            message = "Аккаунт заблокирован" if blocked else "Доступ восстановлен"
            notify(conn, target, "Доступ", message)
            log(conn, actor.id, target, message)


def directory():
    with db.connect() as conn:
        require(conn, "admin")
        return conn.execute(
            """SELECT id,login,display_name,role,blocked,last_login FROM users ORDER BY id"""
        ).fetchall()


def activity(target):
    with db.connect() as conn:
        require(conn, "admin")
        return conn.execute(
            """SELECT created_at,actor,subject,event FROM activity WHERE actor=%s OR subject=%s
        UNION ALL SELECT created_at,owner_id,owner_id,action || ' · ' || entity || ' · ' || result
        FROM audit_log WHERE owner_id=%s ORDER BY 1 DESC""",
            (target, target, target),
        ).fetchall()


def inbox():
    with db.connect() as conn:
        uid = require(conn).id
        return conn.execute(
            "SELECT id,kind,message,created_at,read_at FROM notifications WHERE user_id=%s ORDER BY id DESC",
            (uid,),
        ).fetchall()


def mark_read(number=None):
    with db.connect() as conn:
        uid = require(conn).id
        result = conn.execute(
            "UPDATE notifications SET read_at=now() WHERE user_id=%s AND read_at IS NULL AND (%s::bigint IS NULL OR id=%s)",
            (uid, number, number),
        )
        if number is not None and not result.rowcount:
            raise ValueError("Уведомление недоступно или уже прочитано")


def provision(login, password, name, role):
    with db.connect() as conn:
        admin = require(conn, "admin")
        if role not in ROLES:
            raise ValueError("Неизвестная роль")
        return _create(conn, login, password, name, role, admin.id)
