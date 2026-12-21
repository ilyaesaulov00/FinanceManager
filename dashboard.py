"""Обзор по данным текущей учётной записи."""

from collections import defaultdict
from datetime import date, timedelta
from html import escape

import streamlit as st

from design import html, icon, navigate
from operations import balance
from reports import summary

MONTHS = [
    "янв",
    "фев",
    "мар",
    "апр",
    "май",
    "июн",
    "июл",
    "авг",
    "сен",
    "окт",
    "ноя",
    "дек",
]
COLORS = ["#34343b", "#9d94c1", "#86afa6", "#e3aa78", "#8eabc9", "#ce929f"]


def cash(amount):
    return (f"{amount:,.0f}" if amount == int(amount) else f"{amount:,.2f}").replace(
        ",", " "
    ).replace(".", ",") + " ₽"


def series(items, today, count):
    year, idx = divmod(today.year * 12 + today.month - count, 12)
    start = date(year, idx + 1, 1)
    changes = defaultdict(int)
    value = 0
    for item in items:
        if item.day < start:
            value += item.signed()
        elif item.day <= today:
            changes[item.day] += item.signed()
    points = []
    for i in range((today - start).days + 1):
        day = start + timedelta(days=i)
        value += changes[day]
        points.append((day, value))
    return points


def line(points):
    values = [float(y) for d, y in points]
    bottom, top = min(values), max(values)
    span = max(top - bottom, 1)

    def x(i):
        return 84 + 492 * i / max(1, len(points) - 1)

    def y(v):
        return 15 + (top - v) * 132 / span if top != bottom else 81

    path = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(values))
    end = x(len(points) - 1)
    grid = ""
    for i in range(5):
        if bottom == top and i != 2:
            continue
        val = top - (top - bottom) * i / 4
        label = (
            f"{val:,.0f}".replace(",", " ")
            if abs(val) < 1000000
            else f"{val / 1000000:.1f} млн"
        )
        grid += f'<path d="M84 {y(val)}H576" stroke="#e9e9ee" stroke-dasharray="4 4"/><text class="tick-{i}" x="0" y="{y(val) + 4}">{label}</text>'
    step = max(1, len(points) // 5)
    for i in range(0, len(points), step):
        d = points[i][0]
        if i and i + step / 2 >= len(points) and i != len(points) - 1:
            continue
        grid += f'<text class="day-{i // step}" x="{x(i)}" y="175" text-anchor="middle">{d.day} {MONTHS[d.month - 1]}</text>'
    return f'''<svg class="trend" viewBox="0 0 601 184" role="img" aria-label="Общий баланс по дням в рублях">
    <defs><linearGradient id="shade" x2="0" y2="1"><stop stop-color="#656371" stop-opacity=".19"/><stop offset="1" stop-color="#656371" stop-opacity="0"/></linearGradient></defs>
    {grid}<polygon points="84,152 {path} {end},152" fill="url(#shade)"/>
    <polyline points="{path}" fill="none" stroke="#29292e" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.6"/>
    <circle cx="{end}" cy="{y(values[-1])}" r="5" fill="#222" stroke="white" stroke-width="2"/></svg>'''


def ring(categories):
    total = sum(categories.values())
    parts = list(categories.items())
    if len(parts) > 6:
        parts = parts[:5] + [("Остальное", sum(v for k, v in parts[5:]))]
    offset = 0
    legend = ""
    segments = ""
    for color, (category, value) in zip(COLORS, parts):
        size = float(value / total) * 100
        arc = max(0.01, size - min(0.5, size / 5)) if len(parts) > 1 else size
        segments += f'<circle cx="90" cy="90" r="77" fill="none" pathLength="100" stroke="{color}" stroke-width="17" stroke-dasharray="{arc} {100 - arc}" stroke-dashoffset="{-offset}" transform="rotate(-90 90 90)"/>'
        legend += f'<div class="legendline"><i style="background:{color}"></i>{escape(category)}<span>{cash(value)}</span></div>'
        offset += size
    if not parts:
        return '<div class="blank">Пока расходов нет.<br>После первой покупки здесь появятся категории.</div>'
    return f'<div class="piebox"><div class="ring"><svg viewBox="0 0 180 180" aria-hidden="true">{segments}</svg><strong>{cash(total)}</strong></div><div class="legend">{legend}</div></div>'


def recent(items, readonly=False):
    if readonly and not items:
        return '<div class="blank">Нет операций для просмотра.</div>'
    result = ""
    for t in items[:3]:
        title = t.note.strip() or t.category.name
        sign = "+" if t.category.is_income() else "−"
        style = "positive" if t.category.is_income() else ""
        result += f'<div class="recent"><div class="glyph {style}">{icon(t.category.name)}</div><div class="detail"><b>{escape(title)}</b><small>{t.day.day} {MONTHS[t.day.month - 1]} · {escape(t.category.name)}</small></div><b class="{style}">{sign}{cash(t.amount)}</b></div>'
    return (
        result
        or '<div class="blank">Начните с первого дохода.<br>Новые записи будут появляться здесь.</div>'
    )


def artwork(laptop):
    if laptop:
        return """<svg class="art" viewBox="0 0 200 140" aria-hidden="true"><defs><linearGradient id="metal" x2=".8" y2=".6"><stop stop-color="#fafafa"/><stop offset="1" stop-color="#97979d"/></linearGradient><linearGradient id="glass" x2=".8" y2="1"><stop stop-color="#e0e0e5"/><stop offset="1" stop-color="#45454e"/></linearGradient><clipPath id="screen"><rect x="7" y="6" width="125" height="75" rx="3"/></clipPath></defs><ellipse cx="104" cy="117" rx="83" ry="6" fill="#121216" opacity=".09"/><g transform="translate(49 15) skewX(-11)"><rect width="139" height="90" rx="6" fill="#232327"/><g clip-path="url(#screen)"><rect width="139" height="90" fill="url(#glass)"/><circle cx="105" cy="100" r="78" fill="url(#glass)"/><circle cx="20" cy="105" r="61" fill="url(#metal)"/><path d="M30 90Q115 -8 146 19V90Z" fill="url(#glass)"/></g></g><path d="M32 104H171L153 118H9Z" fill="url(#metal)"/><path d="M40 106H157L147 112H29Z" fill="#66666d"/><path d="M9 118H153L171 104V108L154 122H15Z" fill="#828289"/></svg>"""
    return """<svg class="art" viewBox="0 0 180 130" aria-hidden="true"><g fill="none" stroke-width="13" transform="rotate(-18 90 65)"><ellipse cx="90" cy="65" rx="48" ry="54" stroke="#e3e3e8"/><ellipse cx="90" cy="65" rx="30" ry="34" stroke="#acaeb9"/><circle cx="90" cy="65" r="9" stroke="#34343c"/></g><path d="M90 65L142 13M129 26V9M129 26H146" stroke="#34343c" stroke-width="5" stroke-linecap="round"/></svg>"""


def goal_card(goal):
    if not goal:
        return (
            '<div class="gsummary"><div><h3>Первая цель</h3><span>Выберите, на что хотите накопить.</span></div>'
            + artwork(False)
            + "</div>"
        )
    percent = float(goal.reserved / goal.target) * 100
    laptop = any(word in goal.name.lower() for word in ("ноут", "macbook", "laptop"))
    return f'<div class="gsummary"><div><h3>{escape(goal.name)}</h3><span>{cash(goal.reserved)} из {cash(goal.target)}</span></div>{artwork(laptop)}</div><div class="trackrow"><div><i style="width:{percent}%"></i></div>{percent:.0f}%</div>'


def shortcut(title, action, target):
    left, right = st.columns([2, 1], vertical_alignment="center")
    left.html(f'<h3 class="card-title">{escape(title)}</h3>')
    right.button(
        action + "  →",
        key="go" + target,
        on_click=navigate,
        args=(target,),
        use_container_width=True,
    )


def overview(items, goal, period, readonly=False):
    today = date.today()
    points = series(items, today, period)
    metrics, categories, _ = summary(items, points[0][0], today)
    value = balance(items)
    reserve = goal.reserved if goal else 0
    chart = (
        line(points)
        if items
        else '<div class="blank">Здесь будет динамика вашего баланса</div>'
    )
    html(
        f"""<div class="dash">
    <section class="tile balance"><div class="soft">Доступно сейчас</div><div class="cash">{cash(value - reserve)}</div>
    <div class="soft">Баланс {cash(value)}　 ·　 В резерве {cash(reserve)}</div>
    <div class="trendlabel">Общий баланс по дням, ₽</div>{chart}
    <div class="flows"><div><i class="glyph positive">{icon("in")}</i><div>Доходы<b>{cash(metrics["Доходы"])}</b></div></div><div><i class="glyph negative">{icon("out")}</i><div>Расходы<b>{cash(metrics["Расходы"])}</b></div></div></div>
    </section>
    <section class="tile expenses"><h3>Расходы</h3>{ring(categories)}</section></div>""".replace(
            "\n    ", ""
        )
    )
    with st.container(key="overviewBottom"):
        a, b = st.columns([1.55, 1])
        with a, st.container(key="recent"):
            shortcut("Последние операции", "Все", "Операции")
            html(recent(items, readonly))
        with b, st.container(key="goalcard"):
            shortcut("Цель", "Открыть", "Цель")
            if readonly and not goal:
                st.caption("Активной цели нет")
            else:
                html(goal_card(goal))
