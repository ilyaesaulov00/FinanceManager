"""Личный список категорий с архивом."""

from html import escape
import streamlit as st
import psycopg
import accounts
import categories

TYPES = {"income": "Доход", "expense": "Расход"}


def finish(text):
    st.session_state.pop("snapshot", None)
    st.session_state["flash"] = text
    st.rerun()


@st.dialog("Новая категория")
def create():
    accounts.session.set(st.session_state.get("token", ""))
    with st.form("add_category"):
        name = st.text_input(
            "Название", max_chars=100, placeholder="Например, Обучение"
        )
        kind = st.radio(
            "Тип категории",
            ["expense", "income"],
            format_func=TYPES.get,
            horizontal=True,
        )
        if st.form_submit_button("Создать категорию", type="primary"):
            try:
                categories.change("category_create", name=name, kind=kind)
            except (ValueError, PermissionError) as exc:
                st.warning(str(exc))
            except psycopg.Error:
                st.error("Не удалось сохранить категорию. Повторите попытку.")
            else:
                finish("Категория создана. Она доступна в списке активных.")


@st.dialog("Подтверждение действия")
def confirm(cat):
    accounts.session.set(st.session_state.get("token", ""))
    restore = bool(cat.archived_at)
    st.text(f"Категория «{cat.name}»")
    st.write(
        "Категория снова станет доступна для новых записей."
        if restore
        else "Категория исчезнет из форм новых операций. Проведённые операции, баланс и отчёты сохранятся."
    )
    left, right = st.columns(2)
    if left.button("Подтвердить", type="primary", use_container_width=True):
        try:
            categories.change(
                "unarchive" if restore else "archive", cat.id, confirmed=True
            )
        except (ValueError, PermissionError) as exc:
            st.warning(str(exc))
        except psycopg.Error:
            st.error("Изменения не сохранены. Обновите страницу.")
        else:
            finish(
                "Категория восстановлена" if restore else "Категория перенесена в архив"
            )
    if right.button("Отмена", use_container_width=True):
        st.rerun()


def page(cats, readonly):
    with st.container(key="catalog"):
        left, right = st.columns([3, 1], vertical_alignment="center")
        active = len(categories.select(cats))
        left.caption(f"Активные · {active}　 В архиве · {len(cats) - active}")
        if not readonly and right.button(
            "＋ Новая категория", type="primary", use_container_width=True
        ):
            create()
        a, b, c = st.columns([2, 1, 1])
        text = a.text_input("Поиск по названию", placeholder="Найти категорию")
        kind = b.selectbox("Тип", ["Все", "Доход", "Расход"])
        status = c.selectbox("Состояние", ["Активные", "В архиве", "Все"])
        rows = categories.select(
            cats,
            text,
            {"Активные": "active", "В архиве": "archived", "Все": "all"}[status],
            {"Доход": "income", "Расход": "expense"}.get(kind),
        )
        if not rows:
            st.info("Подходящих категорий нет. Измените поиск или состояние.")
            return
        st.caption(f"Найдено · {len(rows)}")
        for number, cat in sorted(
            rows.items(), key=lambda x: (not x[1].personal, x[1].name.casefold())
        ):
            with st.container(key=f"catrow_{number}"):
                left, right = st.columns([4, 1], vertical_alignment="center")
                archived = cat.archived_at
                status = (
                    f"В архиве с {archived.astimezone():%d.%m.%Y %H:%M}"
                    if archived
                    else "Активна"
                )
                title = "Личная" if cat.personal else "Встроенная"
                sign = "+" if cat.is_income() else "−"
                color = "positive" if cat.is_income() else "negative"
                left.html(
                    f'<div class="cat-item"><i class="glyph {color}">{sign}</i><div><b>{escape(cat.name)}</b><small>{TYPES[cat.kind]} · {title} · {status}</small></div></div>'
                )
                if not readonly and right.button(
                    "Восстановить" if archived else "В архив",
                    key=f"cat_action_{number}",
                    use_container_width=True,
                ):
                    confirm(cat)
