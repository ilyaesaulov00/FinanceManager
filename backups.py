"""Личные снимки финансов. Копии, учётная запись и журнал не откатываются."""

import json
from datetime import date, datetime, timezone
from hashlib import sha256

import accounts
import db
from models import Budget, Goal, Transaction
from operations import available
from transfers import locked


def _create(conn, uid, state, automatic):
    cats, items, limits, goal = state
    ids = {c: i for i, c in cats.items()}
    keys = dict(
        conn.execute("SELECT id,import_key FROM transactions WHERE owner_id=%s", (uid,))
    )
    now = datetime.now(timezone.utc)
    body = {
        "version": 2,
        "categories": [
            [i, c.name, c.kind, c.archived_at.isoformat() if c.archived_at else None]
            for i, c in cats.items()
        ],
        "owner": uid,
        "created": now.isoformat(),
        "items": [
            [t.id, ids[t.category], str(t.amount), str(t.day), t.note, keys[t.id]]
            for t in items
        ],
        "budgets": [[ids[b.category], str(b.period), str(b.limit)] for b in limits],
        "goal": [goal.name, str(goal.target), str(goal.reserved)] if goal else None,
    }
    data = json.dumps(body, ensure_ascii=False).encode()
    return conn.execute(
        """INSERT INTO finance_backups(owner_id,created_at,automatic,payload,checksum)
        VALUES(%s,%s,%s,%s,%s) RETURNING id""",
        (uid, now, automatic, data, sha256(data).hexdigest()),
    ).fetchone()[0]


def create():
    with locked() as (conn, uid, state):
        return _create(conn, uid, state, False)


def listing():
    with db.connect() as conn:
        uid = accounts.require(conn, "write").id
        return conn.execute(
            "SELECT id, created_at,automatic FROM finance_backups WHERE owner_id=%s ORDER BY id DESC",
            (uid,),
        ).fetchall()


def archive_plan(body, cats):
    # До появления личных категорий все встроенные категории были активны.
    if body["version"] == 1:
        records = [[i, c.name, c.kind, None] for i, c in cats.items() if not c.personal]
    else:
        records = body["categories"]
    seen = set()
    active = set()
    kinds = set()
    archived = {}
    for i, name, kind, stamp in records:
        if i in seen or (name, kind) != (cats[i].name, cats[i].kind):
            raise ValueError
        seen.add(i)
        if stamp is None:
            if name.casefold() in active:
                raise ValueError
            active.add(name.casefold())
            kinds.add(kind)
        else:
            when = datetime.fromisoformat(stamp)
            if not when.tzinfo:
                raise ValueError
            archived[i] = when
    if kinds != {"income", "expense"}:
        raise ValueError
    if any(row[1] not in seen for row in body["items"]):
        raise ValueError
    for i, period, _ in body["budgets"]:
        if i not in seen or (
            i in archived and date.fromisoformat(period) >= date.today().replace(day=1)
        ):
            raise ValueError
    # Категории, появившиеся позже, сохраняем для истории и возврата.
    for i in cats.keys() - seen:
        archived[i] = cats[i].archived_at or datetime.now(timezone.utc)
    return archived


def _load(conn, uid, key, cats):
    row = conn.execute(
        "SELECT payload,checksum FROM finance_backups WHERE owner_id=%s AND id=%s FOR SHARE",
        (uid, key),
    ).fetchone()
    if not row:
        raise ValueError("Копия не найдена")
    data, digest = row
    if sha256(data).hexdigest() != digest:
        raise ValueError("Копия повреждена. Контрольная сумма не совпала")
    try:
        body = json.loads(data)
        if body["version"] not in (1, 2) or body["owner"] != uid:
            raise ValueError
        datetime.fromisoformat(body["created"])
        archive_plan(body, cats)
        items = [
            Transaction(i, cats[c], a, date.fromisoformat(d), n)
            for i, c, a, d, n, k in body["items"]
        ]
        limits = [
            Budget(cats[c], date.fromisoformat(d), a) for c, d, a in body["budgets"]
        ]
        goal = Goal(*body["goal"]) if body["goal"] is not None else None
        if available(items, goal.reserved if goal else 0) < 0 or len(
            {(b.period, b.category) for b in limits}
        ) != len(limits):
            raise ValueError
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise ValueError("Некорректное содержимое резервной копии") from exc
    return data, body


def verified_file(key):
    with locked() as (conn, uid, state):
        return _load(conn, uid, key, state[0])[0]


def restore(key, snapshot, *, confirmed=False):
    if not confirmed:
        raise ValueError("Требуется подтверждение восстановления")
    with locked() as (conn, uid, state):
        if snapshot != state:
            raise ValueError("Данные изменились. Проверьте копию повторно")
        _, body = _load(conn, uid, key, state[0])
        safety = _create(conn, uid, state, True)
        # Только для текущей транзакции. При откате флаг исчезнет автоматически.
        conn.execute("SET LOCAL finance.restoring = 'on'")
        conn.execute("DELETE FROM transactions WHERE owner_id=%s", (uid,))
        conn.execute("DELETE FROM budgets WHERE owner_id=%s", (uid,))
        conn.execute("DELETE FROM goals WHERE owner_id=%s", (uid,))
        plan = archive_plan(body, state[0])
        conn.execute("DELETE FROM category_archive WHERE owner_id=%s", (uid,))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO category_archive(owner_id,category_id,archived_at) VALUES (%s,%s,%s)",
                [(uid, i, stamp) for i, stamp in plan.items()],
            )
            cur.executemany(
                """INSERT INTO transactions(id,category_id,amount,transaction_date,description,import_key)
               VALUES(%s,%s,%s,%s,%s,%s)""",
                body["items"],
            )
            cur.executemany(
                "INSERT INTO budgets(category_id,period,limit_amount) VALUES(%s,%s,%s)",
                body["budgets"],
            )
        if body["goal"]:
            conn.execute(
                "INSERT INTO goals(id,name,target_amount,reserved_amount) VALUES(1,%s,%s,%s)",
                body["goal"],
            )
        conn.execute("SET LOCAL finance.restoring = 'off'")
        conn.execute(
            "INSERT INTO audit_log(action,entity,object_id,result) VALUES('restore','backup',%s,'Успех')",
            (key,),
        )
        return safety
