from datetime import date

import psycopg
import streamlit as st

import db
from budgets import calculate
from goals import forecast
from operations import available, balance, find


def rub(amount):
    return f"{amount:,.2f} ₽".replace(",", " ").replace(".", ",")


def main():
    st.set_page_config(page_title="Мои финансы", page_icon="📊", layout="wide")
    today = date.today()
    page = st.sidebar.radio("Мои финансы", ["Обзор", "Операции", "Бюджеты", "Цель"])
    st.sidebar.caption("Личный бюджет · RUB")
    st.title(page)
    snapshot = db.read()
    cats, items, limits, goal = snapshot
    expenses = [i for i, c in cats.items() if not c.is_income()]
    reserved = goal.reserved if goal else 0
    a, b, c = st.columns(3)
    a.metric("Общий баланс", rub(balance(items)))
    b.metric("В резерве", rub(reserved))
    c.metric("Доступно", rub(available(items, reserved)))

    def submit(action, **kwargs):
        db.apply(snapshot, action, **kwargs)
        st.session_state["notice"] = "Изменения сохранены"
        st.rerun()

    def label(i):
        return cats[i].name

    if "notice" in st.session_state:
        st.success(st.session_state.pop("notice"))
    if page in ("Обзор", "Операции"):
        selected = None
        if page == "Операции":
            by_id = {
                t.id: f"№{t.id} · {t.day} · {t.category.name} · {rub(t.signed())}"
                for t in items
            }
            number = st.selectbox(
                "Запись",
                [None, *by_id],
                format_func=lambda i: by_id.get(i, "Новая операция"),
            )
            if number is not None:
                selected = find(items, number)
        with st.form(
            f"operation_{selected.id if selected else 0}", clear_on_submit=not selected
        ):
            left, right = st.columns(2)
            options = list(cats.values())
            idx = options.index(selected.category) if selected else 0
            cat = left.selectbox(
                "Категория",
                list(cats),
                index=idx,
                format_func=lambda i: (
                    ("＋ " if cats[i].is_income() else "− ") + label(i)
                ),
            )
            amount = right.text_input(
                "Сумма, ₽", str(selected.amount) if selected else ""
            )
            day = left.date_input(
                "Дата",
                selected.day if selected else today,
                max_value=today,
                min_value=date(1900, 1, 1),
            )
            note = right.text_input(
                "Комментарий", selected.note if selected else "", max_chars=250
            )
            if st.form_submit_button(
                "Сохранить" if selected else "Добавить операцию", type="primary"
            ):
                submit(
                    "save",
                    cat_id=cat,
                    amount=amount,
                    day=day,
                    note=note,
                    number=selected.id if selected else None,
                )
        if selected and st.checkbox(
            "Подтверждаю удаление", key=f"confirm{selected.id}"
        ):
            if st.button("Удалить операцию"):
                submit("delete", number=selected.id)
        st.subheader("Последние операции" if page == "Обзор" else "История операций")
        if items:
            st.dataframe(
                [
                    {
                        "Дата": t.day,
                        "Категория": t.category.name,
                        "Сумма": rub(t.signed()),
                        "Комментарий": t.note,
                    }
                    for t in (items[:10] if page == "Обзор" else items)
                ],
                hide_index=True,
                use_container_width=True,
            )
        else:
            st.info("Добавьте первый доход, чтобы начать учёт.")
    elif page == "Бюджеты":
        period = st.date_input("Любой день нужного месяца", today).replace(day=1)
        with st.form("limit"):
            cat = st.selectbox("Категория расходов", expenses, format_func=label)
            amount = st.text_input("Лимит на месяц, ₽")
            if st.form_submit_button("Установить или обновить лимит"):
                submit(
                    "budget"
                    if any(
                        b.category == cats[cat] and b.period == period for b in limits
                    )
                    else "add_budget",
                    cat_id=cat,
                    day=period,
                    amount=amount,
                )
        relevant = [limit for limit in limits if limit.period == period]
        if not relevant:
            st.info("В этом месяце лимитов пока нет.")
        for limit in relevant:
            total, left, percent, status = calculate(limit, items)
            st.subheader(limit.category.name)
            st.progress(min(float(percent) / 100, 1.0))
            st.write(f"{rub(total)} из {rub(limit.limit)} · {percent}%")
            if left < 0:
                st.error(f"{status} на {rub(-left)}")
            else:
                st.write(f"{status} · Осталось {rub(left)}")
    elif not goal:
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
        with st.form("reserve", clear_on_submit=True):
            amount = st.text_input("Сумма, ₽")
            if st.form_submit_button("Отложить"):
                submit("reserve", amount=amount)
            if st.form_submit_button("Снять из резерва"):
                submit("release", amount=amount)
        if not goal.remaining():
            cat = st.selectbox("Категория покупки", expenses, format_func=label)
            if st.button("Подтвердить покупку и записать расход", type="primary"):
                submit("buy", cat_id=cat, day=today)
        if st.checkbox("Освободить весь резерв без покупки"):
            if st.button("Отменить цель"):
                submit("cancel")


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        st.warning(str(exc))
    except psycopg.Error:
        st.error(
            "Ошибка PostgreSQL. Проверьте подключение и обновите страницу перед повтором."
        )
