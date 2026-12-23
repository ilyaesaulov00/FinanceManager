import os
from datetime import date

import psycopg
import streamlit as st

import account_views as ui
import accounts as auth
import budgets
import categories
import category_views
import dashboard
import data_views
import db
import design
import operations
from goals import forecast
from views import analytics, audit, filters, rub


def history(items):
    if not items:
        st.info("Нет операций для отображения.")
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
    cats = categories.select(cats)
    if selected and selected.category.archived_at:
        st.info(
            "Категория этой операции в архиве. Восстановите её для редактирования или назначьте активную категорию через групповые действия."
        )
        return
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
            format="DD.MM.YYYY",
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


@st.dialog("Новая операция")
def add_dialog(cats, submit):
    auth.session.set(st.session_state.get("token", ""))
    try:
        edit_form(cats, submit)
    except (ValueError, PermissionError) as error:
        st.warning(str(error))
    except psycopg.Error:
        st.error("Не удалось сохранить операцию. Обновите страницу.")


def journal(cats, items, submit):
    with st.container(key="operationFilters"):
        with st.expander("Поиск, фильтры и CSV", expanded=False):
            filtered = filters(cats, items)
    st.write(f"Найдено **{len(filtered)}** из **{len(items)}**")
    if items and not filtered:
        st.info("По выбранным фильтрам операций нет. Измените условия поиска.")
    else:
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
    if number is not None:
        edit_form(cats, submit, operations.find(filtered, number))
    elif st.button("＋ Добавить операцию", type="primary"):
        add_dialog(cats, submit)


def budget_page(cats, items, limits, submit):
    a, b = st.columns(2)
    period = a.date_input(
        "Любой день нужного месяца", date.today(), format="DD.MM.YYYY"
    ).replace(day=1)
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

    def label(i):
        return cats[i].name

    if not goal and not submit:
        st.info("Активной цели нет")
        return
    with st.container(key="goalcard"):
        design.html(dashboard.goal_card(goal))
    if not goal:
        with st.form("newgoal"):
            name = st.text_input("На что копим?", max_chars=100)
            amount = st.text_input("Стоимость, ₽")
            if st.form_submit_button("Создать цель", type="primary"):
                submit("create", amount=amount, note=name)
    else:
        with st.container(key="goalActions"):
            if submit:
                controls, prediction = st.columns(2)
                with controls.form("reserve", clear_on_submit=True):
                    st.subheader("Резерв")
                    st.caption("Доступно " + rub(operations.available(items, goal.reserved)))
                    amount = st.text_input("Сумма, ₽", placeholder="0,00")
                    deposit, withdraw = st.columns([1, 1.4], gap="small")
                    if deposit.form_submit_button("Отложить", type="primary", use_container_width=True):
                        submit("reserve", amount=amount)
                    if withdraw.form_submit_button("Снять из резерва", use_container_width=True):
                        submit("release", amount=amount)
            else:
                prediction = st.container()
            with prediction.container(key="panel"):
                st.subheader("Прогноз накоплений")
                st.caption("Осталось накопить " + rub(goal.remaining()))
                months, reason = forecast(goal, items, today)
                st.write((f"Прогноз на {months} мес. · " if months else "") + reason)
                st.caption(
                    "Учитываем до трёх полных месяцев после месяца первой операции. "
                    "Предполагаем, что весь свободный остаток идёт на цель."
                )
        if not submit:
            return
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
    design.style()
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))
    auth.session.set(st.session_state.get("token", ""))
    if not auth.session.get():
        ui.welcome()
        return
    user = auth.me()
    messages = auth.inbox()
    readonly = user.role == "observer"
    pages = [
        "Обзор",
        "Операции",
        "Категории",
        "Бюджеты",
        "Цель",
        "Аналитика",
        "История действий",
        "Уведомления",
        "Профиль",
    ]
    if user.role == "admin":
        pages.append("Администрирование")
    if not readonly:
        pages.append("Данные")
    page, logout = design.sidebar(
        user,
        auth.ROLES[user.role],
        pages,
        sum(row[-1] is None for row in messages),
        os.getenv("PGDATABASE") == "finance_demo",
    )
    if logout:
        auth.logout()
        ui.leave("Сеанс завершён")
    if page != "Обзор":
        st.title(page)
    if page == "Администрирование":
        with st.container(key="panel"):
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
    if page == "Категории":
        return category_views.page(snapshot[0], readonly)
    if page == "Данные" and not readonly:
        return data_views.page(snapshot)
    previous = st.session_state.get("snapshot", snapshot)
    st.session_state["snapshot"] = snapshot
    cats, items, limits, goal = snapshot
    if not cats:
        st.warning("Нет категорий. Перезапустите приложение через run.py.")
        return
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
        cols = st.columns(
            [2, 1.16, 1.35] if submit else [3, 1.25], vertical_alignment="center"
        )
        cols[0].title(page)
        period = cols[1].selectbox(
            "Период",
            [1, 3, 6, 12],
            format_func={
                1: "Текущий месяц",
                3: "За 3 месяца",
                6: "За 6 месяцев",
                12: "За 12 месяцев",
            }.get,
            index=1,
            label_visibility="collapsed",
        )
        if submit and cols[2].button(
            "＋ Добавить операцию", type="primary", use_container_width=True
        ):
            add_dialog(cats, submit)
        dashboard.overview(items, goal, period, readonly=readonly)
    elif page == "Операции":
        journal(cats, items, submit)
    elif page == "Бюджеты":
        with st.container(key="panel"):
            budget_page(categories.select(cats), items, limits, submit)
    elif page == "История действий":
        with st.container(key="panel"):
            audit(db.events(), cats)
    elif page == "Аналитика":
        analytics(items)
    else:
        goal_page(categories.select(cats), items, goal, submit)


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
