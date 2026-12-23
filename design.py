"""Общий стиль и навигация. Все иконки локальные, без внешнего CDN."""

from html import escape
from pathlib import Path
from urllib.parse import quote

import streamlit as st

ICONS = {
    "Обзор": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "Операции": "M3 7h17l-4-4 M21 17H4l4 4",
    "Бюджеты": "M20 8H5a2 2 0 0 1 0-4h13v4 M3 6v12a2 2 0 0 0 2 2h15V8 M20 12h-5v4h5",
    "Цель": "M21 12a9 9 0 1 1-9-9 M17 12a5 5 0 1 1-5-5 M12 12l9-9 M16 8V4l3-3v4h4l-3 3z",
    "Аналитика": "M4 20v-6 M10 20V9 M16 20V4 M22 20V12",
    "История действий": "M4 6a10 10 0 1 1-1 10 M3 2v6h6 M12 7v6l4 2",
    "Уведомления": "M5 10a7 7 0 1 1 14 0v4l2 4H3l2-4z M10 21h4",
    "Профиль": "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21a8 7 0 0 1 16 0",
    "Администрирование": "M12 2l9 4v5c0 5-5 9-9 11-4-2-9-6-9-11V6z M8 12l3 3 5-6",
    "Выйти": "M10 3H4v18h6 M9 12h12l-5-5 M21 12l-5 5",
    "Данные": "M3 4h18v16H3z M3 9h18 M9 9v11 M15 9v11 M3 14h18",
    "Категории": "M3 3h9l9 9-9 9-9-9z M7 7h1v1H7z",
    "Продукты": "M2 4h3l3 12h11l3-9H6 M10 20h.3 M18 20h.3",
    "Транспорт": "M6 4h12l3 8v6H3v-6z M4 12h16 M6 18v2 M18 18v2 M7 15h1 M16 15h1",
    "Жильё": "M3 11l9-8 9 8v10h-6v-7H9v7H3z",
    "Техника": "M5 4h14v12H5z M2 19h20",
    "Развлечения": "M3 5h18v14H3z M10 9l5 3-5 3z",
    "in": "M18 6L6 18 M6 8v10h10",
    "out": "M6 18L18 6 M8 6h10v10",
}
LOGO_ICON = """<svg xmlns="http://www.w3.org/2000/svg" width="35" height="35" viewBox="0 0 36 36"><rect width="36" height="36" rx="11" fill="#222326"/><path d="M6 23L14 10H19L11 23ZM14 26L23 10H28L19 26ZM23 26L29 16V26Z" fill="white"/></svg>"""
LOGO = f'<div class="brand">{LOGO_ICON}Мои финансы</div>'


def icon(name, color="currentColor"):
    path = ICONS.get(name, ICONS["Бюджеты"])
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="{path}"/></svg>'


def html(value):
    st.markdown(value, unsafe_allow_html=True)


def style():
    css = Path(__file__).with_name("graphite.css").read_text(encoding="utf-8")
    logo = quote(LOGO_ICON, safe="")
    css += f'.st-key-home button::before{{background-image:url("data:image/svg+xml,{logo}")}}'
    for idx, name in enumerate(ICONS):
        svg = quote(icon(name, "#343438"), safe="")
        css += f'.st-key-link{idx} button::before{{background-image:url("data:image/svg+xml,{svg}")}}'
    st.html("<style>" + css + "</style>")


def navigate(page):
    st.session_state["route"] = page


def sidebar(user, role, pages, count, demo):
    current = st.session_state.get("route", "Обзор")
    if current not in pages:
        current = "Обзор"
    with st.sidebar:
        st.button(
            "Мои финансы", key="home", on_click=navigate, args=("Обзор",),
            use_container_width=True,
        )
        with st.container(key="menu"):
            for i, page in enumerate(pages):
                if page == "Уведомления":
                    st.divider()
                st.button(
                    page,
                    key=f"link{list(ICONS).index(page)}",
                    type="primary" if page == current else "secondary",
                    on_click=navigate,
                    args=(page,),
                    use_container_width=True,
                )
        if count:
            st.html(f'<style>.st-key-link6 button::after{{content:"{count}";}}</style>')
        with st.container(key="identity"):
            st.html(
                f'<div class="person"><span>{escape(user.name[0].upper())}</span><div><b>{escape(user.name)}</b><small>{role}</small></div></div>'
            )
            logout = st.button("Выйти", key="link9", use_container_width=True)
            st.caption("Демо · учебные данные" if demo else "Личный бюджет · RUB")
    return current, logout
