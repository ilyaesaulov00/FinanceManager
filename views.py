import csv
from datetime import date

import streamlit as st

import accounts
import db
import reports


def rub(amount):
    return f"{amount:,.2f} ₽".replace(",", " ").replace(".", ",")


def download(label, filename, build, *args):
    try:
        if accounts.me().role == "observer":
            return
        if build is reports.transactions_csv:
            data = db.export(numbers=[t.id for t in args[0]])
        else:
            data = db.export(period=args[-2:])
        st.download_button(label, data, filename, "text/csv", use_container_width=True)
    except (OSError, ValueError, csv.Error, RuntimeError, MemoryError):
        st.error("CSV не сформирован. Сократите период и повторите выгрузку.")


def filters(cats, items):
    keys = ("query", "kind", "dates", "categories", "low", "high", "order", "direction")

    def reset():
        for key in keys:
            st.session_state.pop("flt_" + key, None)

    a, b, c = st.columns([2, 1, 1.3])
    text = a.text_input("Категория или комментарий", key="flt_query")
    kind = b.selectbox("Тип", ["Все", "Доходы", "Расходы"], key="flt_kind")
    dates = c.date_input(
        "Период",
        value=[],
        format="DD.MM.YYYY",
        min_value=date(1900, 1, 1),
        max_value=date.today(),
        key="flt_dates",
    )
    a, b, c = st.columns([2, 1, 1.3])
    categories = a.multiselect(
        "Категории",
        [v.name for v in cats.values()],
        placeholder="Все категории",
        key="flt_categories",
    )
    low = b.text_input("От, ₽", key="flt_low")
    high = c.text_input("До, ₽", key="flt_high")
    a, b, c = st.columns([1, 1.4, 1], vertical_alignment="bottom")
    order = a.selectbox("Сортировка", list(reports.SORT), key="flt_order")
    direction = b.selectbox(
        "Порядок", ["По убыванию", "По возрастанию"], key="flt_direction"
    )
    c.button("Сбросить фильтры", on_click=reset, use_container_width=True)
    if len(dates) == 1:
        st.info("Укажите конец периода")
        st.stop()
    start, end = dates or (None, None)
    filtered = reports.select(
        items,
        text,
        {"Доходы": "income", "Расходы": "expense"}.get(kind),
        start,
        end,
        categories,
        low,
        high,
        order,
        direction == "По убыванию",
    )
    st.write(f"Найдено **{len(filtered)}** из **{len(items)}**")
    if items:
        a, b = st.columns(2)
        with a:
            download(
                "Все операции · CSV", "operations.csv", reports.transactions_csv, items
            )
        with b:
            if filtered:
                download(
                    "Результаты поиска · CSV",
                    "selection.csv",
                    reports.transactions_csv,
                    filtered,
                )
    return filtered


def analytics(items):
    if not items:
        st.info("Пока нет операций для расчёта показателей.")
        return
    dates = st.date_input(
        "Период отчёта",
        (min(t.day for t in items), date.today()),
        format="DD.MM.YYYY",
        min_value=date(1900, 1, 1),
        max_value=date.today(),
    )
    if len(dates) != 2:
        st.info("Укажите обе границы периода")
        return
    metrics, categories, months = reports.summary(items, *dates)
    if not months:
        st.info("За этот период операций нет.")
        return
    for offset in (0, 3):
        for col, (label, value) in zip(
            st.columns(3), list(metrics.items())[offset : offset + 3]
        ):
            col.metric(label, value if isinstance(value, int) else rub(value))
    st.caption(
        "Разница равна доходам за вычетом расходов за период. Средний расход рассчитан на одну покупку."
    )
    left, right = st.columns(2)
    with left, st.container(key="chartA"):
        st.subheader("Расходы по категориям")
        if categories:
            st.bar_chart(
                {
                    "Категория": list(categories),
                    "Расходы": [float(x) for x in categories.values()],
                },
                x="Категория",
                y="Расходы",
                color="#636371",
                height=255,
            )
            st.dataframe(
                [{"Категория": k, "Расходы": rub(v)} for k, v in categories.items()],
                hide_index=True,
                use_container_width=True,
            )
        else:
            st.info("В периоде есть только поступления.")
    with right, st.container(key="chartB"):
        st.subheader("Движение по месяцам")
        st.bar_chart(
            {
                "Месяц": list(months),
                "Доходы": [float(x[0]) for x in months.values()],
                "Расходы": [float(x[1]) for x in months.values()],
            },
            x="Месяц",
            y=["Доходы", "Расходы"],
            stack=False,
            color=["#87ad9d", "#bc8c7c"],
            height=255,
        )
        st.caption("Показаны месяцы, в которых были операции.")
        download(
            "Скачать отчёт · CSV",
            "analytics.csv",
            reports.report_csv,
            metrics,
            categories,
            months,
            *dates,
        )


def audit(events):
    entities = {
        "transactions": "Операция",
        "goals": "Цель",
        "budgets": "Бюджет",
        "backup": "Копия",
    }
    actions = {
        "INSERT": "Создание",
        "UPDATE": "Изменение",
        "DELETE": "Удаление",
        "save": "Создание",
        "edit": "Изменение",
        "delete": "Удаление",
        "budget": "Изменение",
        "add_budget": "Создание",
        "delete_budget": "Удаление",
        "create": "Создание",
        "cancel": "Отмена",
        "reserve": "Пополнение",
        "release": "Снятие",
        "buy": "Покупка",
        "bulk_delete": "Массовое удаление",
        "restore": "Восстановление",
        "bulk_category": "Массовая смена категории",
    }
    if not events:
        st.info("Журнал пока пуст. Здесь появятся изменения данных.")
        return
    a, b, c = st.columns(3)
    obj = a.selectbox("Объект", ["Все", *entities.values()])
    action = b.selectbox("Действие", ["Все", *dict.fromkeys(actions.values())])
    result = c.selectbox("Результат", ["Все", "Успех", "Отказ"])
    rows = []
    for stamp, verb, entity, key, status, before, after in events:
        label = entities.get(entity, entity)
        what = actions.get(verb, verb)
        if (
            obj not in ("Все", label)
            or action not in ("Все", what)
            or result not in ("Все", status)
        ):
            continue
        rows.append(
            {
                "Время": stamp.astimezone().strftime("%d.%m.%Y %H:%M:%S %z"),
                "Действие": what,
                "Объект": label,
                "ID": str(key) if key else "—",
                "Результат": status,
                "До": before or "—",
                "После": after or "—",
            }
        )
    st.caption(f"Событий: {len(rows)} · Личный журнал")
    if not rows:
        st.info("По выбранным условиям записей нет.")
        return
    st.dataframe(
        [{k: v for k, v in r.items() if k not in ("До", "После")} for r in rows],
        hide_index=True,
        use_container_width=True,
        height=310,
    )
    selected = st.selectbox(
        "Подробности события",
        range(len(rows)),
        format_func=lambda i: f"{i + 1}. " + " · ".join(list(rows[i].values())[:5]),
    )
    for col, name in zip(st.columns(2), ("До", "После")):
        col.markdown("**" + name + "**")
        if rows[selected][name] == "—":
            col.caption("Нет значения")
        else:
            col.json(rows[selected][name])
