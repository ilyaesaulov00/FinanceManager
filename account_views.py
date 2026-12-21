"""Экраны доступа и управления аккаунтом."""

from html import escape
import streamlit as st
import accounts as auth
import design


def leave(message):
    st.session_state.clear()
    st.session_state["flash"] = message
    st.rerun()


def notify(message):
    st.session_state["flash"] = message
    st.rerun()


def credentials():
    login = st.text_input("Логин", max_chars=32)
    password = st.text_input("Пароль", type="password", max_chars=128)
    return login, password


def welcome():
    with st.container(key="entry"):
        design.html(design.LOGO)
        st.caption("Личный бюджет, накопления и отчёты")
        mode = st.radio(
            "Доступ",
            ["Вход", "Регистрация"],
            horizontal=True,
            label_visibility="collapsed",
        )
        with st.form("entry" + mode, clear_on_submit=True):
            login, password = credentials()
            if mode == "Регистрация":
                name = st.text_input("Имя в профиле", max_chars=80)
                repeat = st.text_input("Пароль ещё раз", type="password")
                st.caption(
                    "От 8 символов. Новая учётная запись получает роль пользователя."
                )
                if st.form_submit_button("Зарегистрироваться", type="primary"):
                    if password != repeat:
                        raise ValueError("Пароли не совпали")
                    auth.register(login, password, name)
                    st.success("Аккаунт создан. Переключитесь на «Вход».")
            elif st.form_submit_button(
                "Войти", type="primary", use_container_width=True
            ):
                token = auth.login(login, password)
                st.session_state.clear()
                st.session_state["token"] = token
                st.rerun()


def profile(user):
    st.caption(f"Логин · {user.login}   /   {auth.ROLES[user.role]}")
    a, b = st.columns(2)
    with a, st.form("profile"):
        st.subheader("Личные данные")
        name = st.text_input("Имя в профиле", user.name, max_chars=80)
        if st.form_submit_button("Сохранить имя", type="primary"):
            auth.profile(name)
            notify("Имя изменено")
    with b, st.form("password", clear_on_submit=True):
        st.subheader("Сменить пароль")
        old = st.text_input("Текущий пароль", type="password")
        new = st.text_input("Новый пароль", type="password", max_chars=128)
        repeat = st.text_input("Повтор нового пароля", type="password")
        st.caption("После смены пароля войдите заново на всех устройствах.")
        if st.form_submit_button("Изменить пароль", type="primary"):
            if new != repeat:
                raise ValueError("Пароли не совпали")
            auth.change_password(old, new)
            leave("Пароль изменён. Войдите заново.")


def inbox(messages):
    unread = sum(row[-1] is None for row in messages)
    if not messages:
        st.info("Уведомлений пока нет")
        return
    with st.container(key="mailhead"):
        a, b = st.columns(2, vertical_alignment="center")
        a.write(f"Непрочитанных **{unread}** из **{len(messages)}**")
        if b.button("Отметить все прочитанными", disabled=not unread, key="read_all"):
            auth.mark_read()
            st.rerun()
    for number, kind, body, stamp, seen in messages:
        with st.container(key=f"letter_{number}"):
            left, right = st.columns([9, 1], vertical_alignment="center")
            title = escape(body)
            if seen:
                title = f"<s>{title}</s>"
            left.html(
                f'<div class="letter"><small>{stamp.astimezone():%d.%m.%Y %H:%M} · {escape(kind)}</small>'
                f"<div>{title}</div></div>"
            )
            if seen:
                right.html(
                    '<div class="checked" title="Прочитано" aria-label="Прочитано">✓</div>'
                )
            elif right.button("Отметить прочитанным", key=f"dot_{number}"):
                auth.mark_read(number)
                st.rerun()


def panel(user):
    rows = auth.directory()
    names = {r[0]: r[1] for r in rows}
    blocked = sum(r[4] for r in rows)
    admins = sum(r[3] == "admin" and not r[4] for r in rows)
    for col, name, count in zip(
        st.columns(4),
        ["Аккаунты", "Активны", "Заблокированы", "Активные администраторы"],
        [len(rows), len(rows) - blocked, blocked, admins],
    ):
        col.metric(name, count)
    with st.expander("Создать учётную запись"):
        with st.form("provision", clear_on_submit=True):
            login, password = credentials()
            name = st.text_input("Имя в профиле")
            role = st.selectbox(
                "Начальная роль",
                ["user", "observer", "admin"],
                format_func=auth.ROLES.get,
            )
            if st.form_submit_button("Создать аккаунт"):
                auth.provision(login, password, name, role)
                notify("Аккаунт создан")
    query = st.text_input("Поиск по логину или имени").strip().casefold()
    visible = {r[0]: r for r in rows if query in (r[1] + " " + r[2]).casefold()}
    if not visible:
        st.info("Пользователи не найдены")
        return
    st.dataframe(
        [
            {
                "Логин": login,
                "Имя": name,
                "Роль": auth.ROLES[role],
                "Доступ": "Заблокирован" if lock else "Активен",
                "Последний вход": last.astimezone().strftime("%d.%m.%Y %H:%M")
                if last
                else "Ещё не входил",
            }
            for _, login, name, role, lock, last in visible.values()
        ],
        hide_index=True,
        use_container_width=True,
    )
    target = st.selectbox("Учётная запись", list(visible), format_func=names.get)
    _, _, _, current, locked, _ = visible[target]
    with st.form(f"access{target}-{current}-{locked}"):
        a, b = st.columns(2)
        role = a.selectbox(
            "Роль",
            list(auth.ROLES),
            index=list(auth.ROLES).index(current),
            format_func=auth.ROLES.get,
        )
        block = b.checkbox("Заблокировать аккаунт", locked)
        confirm = st.checkbox(
            "Подтверждаю изменение прав и завершение сеансов этой записи"
        )
        if st.form_submit_button("Применить изменения", type="primary"):
            if not confirm:
                raise ValueError("Подтвердите изменение доступа")
            auth.manage(target, role, block)
            if user.id == target:
                leave("Права изменены. Войдите снова.")
            notify("Настройки доступа обновлены")
    st.subheader("Активность · " + names[target])
    events = auth.activity(target)
    st.dataframe(
        [
            {
                "Дата и время": stamp.astimezone().strftime("%d.%m.%Y %H:%M:%S"),
                "Кто": names[actor],
                "Аккаунт": names[subject],
                "Событие": event,
            }
            for stamp, actor, subject, event in events
        ],
        hide_index=True,
        use_container_width=True,
    )
