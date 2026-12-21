"""Экран управления личными данными."""

from hashlib import sha256
from pathlib import Path
import streamlit as st
from reports import encode
import transfers


def show_result(rows, preview=False):
    errors = [row for row in rows if row["Причина"]]
    label = "Готово" if preview else "Выполнено"
    st.subheader(f"{label} · {len(rows) - len(errors)}   /   Отклонено · {len(errors)}")
    st.dataframe(
        [
            {**r, "Причина": r["Причина"] or ("Готово" if preview else "Успех")}
            for r in rows
        ],
        hide_index=True,
        use_container_width=True,
    )
    if errors:
        file = encode([list(errors[0]), *[list(r.values()) for r in errors]])
        st.download_button(
            "Скачать отчёт об ошибках",
            file,
            "errors.csv",
            "text/csv",
            key=f"errors_{preview}",
        )


def done(rows):
    st.session_state["outcome"] = rows
    st.rerun()


def upload(state):
    st.caption(
        "CSV · UTF-8 · разделитель ; · до 1000 записей. Сначала укажите поступления, затем расходы."
    )
    st.download_button(
        "Скачать образец",
        Path(__file__).with_name("examples").joinpath("valid.csv").read_bytes(),
        "example.csv",
        "text/csv",
    )
    file = st.file_uploader("Загрузите файл операций", type=["csv"])
    if not file:
        return
    data = file.getvalue()
    rows = transfers.import_csv(file.name, data)
    show_result(rows, True)
    if not any(not r["Причина"] for r in rows):
        return
    key = sha256(data + repr(state).encode()).hexdigest()
    agree = st.checkbox("Подтверждаю импорт корректных строк", key=key)
    if st.button("Импортировать", disabled=not agree, type="primary"):
        done(transfers.import_csv(file.name, data, confirm=True, snapshot=state))


def page(state):
    if "outcome" in st.session_state:
        st.caption("Итог последней обработки")
        show_result(st.session_state["outcome"])
        if st.button("Продолжить"):
            del st.session_state["outcome"]
            st.rerun()
        return
    mode = st.radio(
        "Раздел",
        ["Импорт CSV", "Групповые действия"],
        horizontal=True,
        label_visibility="collapsed",
    )
    if mode == "Импорт CSV":
        upload(state)
    else:
        group(state)


def group(state):
    cats, items, _, _ = state
    if not items:
        st.info("Операций пока нет")
        return
    labels = {
        t.id: f"№{t.id} · {t.day} · {t.category.name} · {t.signed()} ₽ · {t.note}"
        for t in items
    }
    selected = st.multiselect(
        "Операции",
        list(labels),
        format_func=labels.get,
        placeholder="Поиск по номеру, категории или комментарию",
    )
    st.subheader(f"Выбрано · {len(selected)}")
    action = st.radio("Действие", ["Сменить категорию", "Удалить"], horizontal=True)
    change = action == "Сменить категорию"
    cid = (
        st.selectbox("Новая категория", list(cats), format_func=lambda i: cats[i].name)
        if change
        else None
    )
    if not selected:
        return
    st.caption(
        "Проверка идёт в порядке выбора. Допустимые изменения сохранятся, остальные будут отклонены."
    )
    key = sha256(repr((selected, action, cid, state)).encode()).hexdigest()
    confirm = st.checkbox(
        "Подтверждаю смену категории"
        if change
        else "Подтверждаю удаление выбранных записей",
        key=key,
    )
    if st.button("Применить", type="primary", disabled=not confirm):
        done(
            transfers.bulk(
                state, selected, "bulk_category" if change else "bulk_delete", cid
            )
        )
