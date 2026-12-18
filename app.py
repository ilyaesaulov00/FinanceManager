import accounts as auth
import account_views as ui
import os
from datetime import date

import psycopg
import streamlit as st

import budgets
import db
import operations
from goals import forecast


from views import audit, rub, filters, analytics


def history(items):
    if not items:
        st.info("Операций нет. Добавьте доход или измените фильтры.")
        return
    st.dataframe(
        [
            {
                "Дата": t.day.strftime("%d.%m.%Y"),
                "Категория": t.category.name,
                "Сумма": rub(t.signed()),
                "Комментарий": t.note,
            }
            for t in items
        ],
        hide_index=True,
        use_container_width=True,
    )


def edit_form(cats, submit, selected=None):
    number = selected.id if selected else None
    with st.form(f"operation_{number}"):
        left, right = st.columns(2)
        idx = list(cats.values()).index(selected.category) if selected else 0
        cat = left.selectbox(
            "Категория",
            list(cats),
            index=idx,
            format_func=lambda i: (
                ("＋ " if cats[i].is_income() else "− ") + cats[i].name
            ),
        )
        amount = right.text_input("Сумма, ₽", str(selected.amount) if selected else "")
        day = left.date_input(
            "Дата",
            selected.day if selected else date.today(),
            max_value=date.today(),
            min_value=date(1900, 1, 1),
        )
        note = right.text_input(
            "Комментарий", selected.note if selected else "", max_chars=250
        )
        repeat = st.checkbox("Разрешить повтор одинаковой операции")
        if st.form_submit_button(
            "Сохранить изменения" if selected else "Добавить операцию", type="primary"
        ):
            submit(
                "save",
                cat_id=cat,
                amount=amount,
                day=day,
                note=note,
                number=number,
                confirm_repeat=repeat,
            )
    if selected and st.checkbox("Подтверждаю удаление", key=f"confirm{number}"):
        if st.button("Удалить операцию"):
            submit("delete", number=number)


def journal(cats, items, submit):
    filtered = filters(cats, items)
    history(filtered)
    if not submit:
        return
    labels = {
        t.id: f"№{t.id} · {t.day} · {t.category.name} · {rub(t.signed())}"
        for t in filtered
    }
    number = st.selectbox(
        "Добавление и редактирование",
        [None, *labels],
        format_func=lambda i: labels.get(i, "Новая операция"),
    )
    edit_form(
        cats, submit, operations.find(filtered, number) if number is not None else None
    )


def budget_page(cats, items, limits, submit):
    a, b = st.columns(2)
    period = a.date_input("Любой день нужного месяца", date.today()).replace(day=1)
    query = b.text_input("Поиск по названию категории")
    choices = {i: c.name for i, c in cats.items() if not c.is_income()}
    if not choices:
        st.info("Нет категорий расходов")
        return
    if submit:
        cat = st.selectbox(
            "Категория для настройки лимита", list(choices), format_func=choices.get
        )
        existing = next(
            (x for x in limits if x.period == period and x.category == cats[cat]), None
        )
        key = f"{cat}_{period}_{existing.limit if existing else 'new'}"
        with st.form("limit" + key):
            amount = st.text_input(
                "Лимит на месяц, ₽", str(existing.limit) if existing else ""
            )
            if st.form_submit_button(
                "Изменить лимит" if existing else "Создать лимит", type="primary"
            ):
                submit(
                    "budget" if existing else "add_budget",
                    cat_id=cat,
                    day=period,
                    amount=amount,
                )
        if existing and st.checkbox("Подтверждаю удаление лимита", key="del" + key):
            if st.button("Удалить лимит"):
                submit("delete_budget", cat_id=cat, day=period)
    visible = budgets.search(limits, query, period)
    if not visible:
        st.info("Лимитов за этот месяц по выбранным условиям нет.")
    for limit in visible:
        total, left, percent, status = budgets.calculate(limit, items)
        with st.container(border=True):
            st.subheader(limit.category.name)
            st.progress(min(float(percent) / 100, 1.0))
            st.write(f"{rub(total)} из {rub(limit.limit)} · {percent}%")
            if left < 0:
                st.error(f"{status} на {rub(-left)}")
            else:
                st.write(f"{status} · Осталось {rub(left)}")


def goal_page(cats, items, goal, submit):
    today = date.today()
    expenses = [i for i, c in cats.items() if not c.is_income()]
    reserved = goal.reserved if goal else 0

    def label(i):
        return cats[i].name

    if not goal and not submit:
        st.info("Активной цели нет")
        return
    if not goal:
        with st.form("newgoal"):
            name = st.text_input("На что копим?", max_chars=100)
            amount = st.text_input("Стоимость, ₽")
            if st.form_submit_button("Создать цель"):
                submit("create", amount=amount, note=name)
    else:
        st.subheader(goal.name)
        st.progress(float(goal.reserved / goal.target))
        st.write(
            f"Отложено {rub(reserved)} из {rub(goal.target)}. Осталось {rub(goal.remaining())}"
        )
        months, reason = forecast(goal, items, today)
        st.info((f"Прогноз: {months} мес. · " if months else "") + reason)
        st.caption(
            "Расчёт по последним полным месяцам после месяца первой записи, максимум за три. Весь свободный остаток направляется на цель."
        )
        if not submit:
            return
        with st.form("reserve", clear_on_submit=True):
            amount = st.text_input("Сумма, ₽")
            if st.form_submit_button("Отложить"):
                submit("reserve", amount=amount)
            if st.form_submit_button("Снять из резерва"):
                submit("release", amount=amount)
        if not goal.remaining():
            cat = st.selectbox("Категория покупки", expenses, format_func=label)
            if st.checkbox("Подтверждаю списание и закрытие цели") and st.button(
                "Подтвердить покупку и записать расход", type="primary"
            ):
                submit("buy", cat_id=cat, day=today)
        if st.checkbox("Освободить весь резерв без покупки"):
            if st.button("Отменить цель"):
                submit("cancel")


def main():
    st.set_page_config(page_title="Мои финансы", page_icon="📊", layout="wide")
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))
    auth.session.set(st.session_state.get("token", ""))
    if not auth.session.get():
        ui.welcome()
        return
    user = auth.me()
    messages = auth.inbox()
    readonly = user.role == "observer"
    st.sidebar.title("Мои финансы")
    st.sidebar.text(user.name)
    st.sidebar.caption(auth.ROLES[user.role])
    pages = [
        "Обзор",
        "Операции",
        "Бюджеты",
        "Цель",
        "Аналитика",
        "Журнал",
        "Уведомления",
        "Профиль",
    ]
    if user.role == "admin":
        pages.append("Администрирование")
    page = st.sidebar.radio("Раздел", pages)
    st.sidebar.write(f"Непрочитанных: **{sum(row[-1] is None for row in messages)}**")
    if st.sidebar.button("Выйти", use_container_width=True):
        auth.logout()
        ui.leave("Сеанс завершён")
    st.sidebar.caption(
        "Демо · учебные данные"
        if os.getenv("PGDATABASE") == "finance_demo"
        else "Личный бюджет · RUB"
    )
    st.title(page)
    if page == "Администрирование":
        return ui.panel(user)
    if page == "Профиль":
        return ui.profile(user)
    if page == "Уведомления":
        return ui.inbox(messages)
    if readonly:
        st.info(
            "Режим наблюдателя. Доступен просмотр собственных данных без изменений и выгрузки."
        )
    snapshot = db.read()
    previous = st.session_state.get("snapshot", snapshot)
    st.session_state["snapshot"] = snapshot
    cats, items, limits, goal = snapshot
    if not cats:
        st.warning("Нет категорий. Перезапустите приложение через run.py.")
        return
    reserved = goal.reserved if goal else 0
    a, b, c = st.columns(3)
    a.metric("Общий баланс", rub(operations.balance(items)))
    b.metric("В резерве", rub(reserved))
    c.metric("Доступно", rub(operations.available(items, reserved)))
    if "notice" in st.session_state:
        st.success(st.session_state.pop("notice"))

    def submit(action, **kwargs):
        if previous != snapshot:
            raise ValueError(
                "Данные изменились в другой вкладке. Проверьте форму и повторите."
            )
        db.apply(snapshot, action, **kwargs)
        del st.session_state["snapshot"]
        st.session_state["notice"] = "Изменения сохранены"
        st.rerun()

    if readonly:
        submit = None
    if page == "Обзор":
        if submit:
            edit_form(cats, submit)
        st.subheader("Последние операции")
        history(items[:10])
    elif page == "Операции":
        journal(cats, items, submit)
    elif page == "Бюджеты":
        budget_page(cats, items, limits, submit)
    elif page == "Журнал":
        audit(db.events())
    elif page == "Аналитика":
        analytics(items)
    else:
        goal_page(cats, items, goal, submit)


if __name__ == "__main__":
    try:
        main()
    except PermissionError as exc:
        ui.leave(str(exc))
    except ValueError as exc:
        st.warning(str(exc))
    except psycopg.IntegrityError:
        st.error(
            "Проверьте уникальность записи и связь с категорией. Изменения отменены."
        )
    except psycopg.Error:
        st.error(
            "Ошибка PostgreSQL. Проверьте подключение и обновите страницу перед повтором."
        )
