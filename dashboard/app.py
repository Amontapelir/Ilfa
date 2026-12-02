"""Дашборд: обзор, карточка пациента, очередь задач, качество данных.

Ходит в API (а не в DuckDB напрямую): так доступ идёт через роли, а файл базы
открывает только один процесс. Страница «ROI-калькулятор» — в pages/roi.py.
"""
from __future__ import annotations

import os
from decimal import Decimal

import httpx
import pandas as pd
import streamlit as st

API_URL = os.getenv("ILFA_API_URL", "http://localhost:8010")
st.set_page_config(page_title="Ильфа: маркетинг, который помнит каждого", layout="wide")


def api(method: str, path: str, **kwargs):
    """Запрос к API с ролью и токеном из боковой панели."""
    headers = {"X-Role": st.session_state["role"], "X-Token": st.session_state["token"]}
    try:
        r = httpx.request(method, f"{API_URL}{path}", headers=headers, timeout=30, **kwargs)
    except httpx.HTTPError as exc:
        st.error(f"API недоступен ({API_URL}): {exc}")
        st.stop()
    if r.status_code >= 400:
        st.error(f"{r.status_code}: {r.json().get('detail', r.text)}")
        st.stop()
    return r.json()


def money(value: str | None) -> str:
    """Строка из API → «1 234 567 ₽» (только для показа)."""
    return "—" if value is None else f"{Decimal(value):,.0f} ₽".replace(",", " ")


def overview() -> None:
    st.header("Обзор")
    data = api("GET", "/analytics/overview")
    t = data["totals"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Пациентов", f"{t['patients']:,}".replace(",", " "))
    c2.metric("Выручка за период", money(t["revenue"]))
    c3.metric("Дата расчёта", t["as_of"])

    st.subheader("Выручка по месяцам")
    monthly = pd.DataFrame(data["monthly"])
    monthly["revenue"] = monthly["revenue"].map(lambda x: float(Decimal(x)))  # float только для графика
    st.bar_chart(monthly.set_index("month")["revenue"])
    st.caption("История 12 месяцев: сезонность по одному году не подтверждена повторением.")

    left, right = st.columns(2)
    with left:
        st.subheader("Концентрация выручки")
        conc = pd.DataFrame(data["concentration"])
        conc["quintile"] = conc["quintile"].astype(str)
        conc["share"] = conc["share"].map(lambda x: float(Decimal(str(x)) * 100))
        st.bar_chart(conc.set_index("quintile")["share"], y_label="Доля выручки, %")
        st.caption("Квинтиль 1 — 20% самых платящих пациентов; по оси доля выручки, %.")
    with right:
        st.subheader("Давность последнего визита")
        st.bar_chart(pd.DataFrame(data["recency"]).set_index("bucket")["patients"])
        st.caption("Дни с последнего визита на дату расчёта.")

    st.subheader("Топ услуг по выручке")
    services = api("GET", "/analytics/services", params={"limit": 15})
    df = pd.DataFrame(services["items"])[["name", "category", "lines", "patients", "revenue"]]
    df["revenue"] = df["revenue"].map(money)
    st.dataframe(df, hide_index=True, width="stretch")
    st.caption(f"Показано {len(services['items'])} из {services['total']} услуг. "
               "Это выручка, а не прибыль: себестоимости в выгрузке нет.")

    st.subheader("Сегменты")
    seg = api("GET", "/segments")
    st.dataframe(pd.DataFrame(seg["items"]), hide_index=True, width="stretch")

    ltv = api("GET", "/analytics/ltv")
    st.subheader("LTV")
    st.write(f"Платящих: {ltv['paying']}; средняя выручка {money(ltv['mean_paying'])}, "
             f"медиана {money(ltv['median_paying'])}, 90-й процентиль {money(ltv['p90_paying'])}.")
    st.caption(ltv["note"])


def patient_card() -> None:
    st.header("Карточка пациента")
    listing = api("GET", "/patients", params={"limit": 200})
    st.caption(f"В списке {len(listing['items'])} из {listing['total']} по убыванию выручки.")
    options = {f"№{i['patient_id']} · {money(i['monetary'])} · {i['recency_days']} дн. назад": i["patient_id"]
               for i in listing["items"]}
    manual = st.number_input("Или номер пациента", min_value=0, value=0, step=1)
    pid = int(manual) or options[st.selectbox("Пациент", list(options))]
    card = api("GET", f"/patients/{pid}")
    f = card["features"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Выручка", money(f["monetary"]))
    c2.metric("Дней с визитами", f["visit_days"])
    c3.metric("Давность, дн.", f["recency_days"])
    c4.metric("Средний чек", money(f["avg_check"]))
    st.subheader("Сегменты и почему")
    for s in card["segments"]:
        st.write(f"**{s['segment_code']}**: {s['reason']}")
    rec = card["recommendation"]
    if rec:
        st.subheader("Рекомендация")
        st.info(rec["message"])
        st.caption(f"{rec['explanation']} · статус: {rec['status']} · группа пилота: {rec['pilot_group']}")
    st.subheader("Визиты")
    for v in card["visits"]:
        with st.expander(f"{v['visit_date']} · карточка {v['visit_id']}" + ("" if v["has_services"] else " · без услуг")):
            if v["lines"]:
                df = pd.DataFrame(v["lines"])
                df["amount"] = df["amount"].map(money)
                st.dataframe(df[["service", "doctor", "qty", "amount"]], hide_index=True, width="stretch")


def queue() -> None:
    st.header("Очередь задач")
    data = api("GET", "/recommendations", params={"limit": 200})
    st.caption(f"Новых рекомендаций тестовой группы: {data['total']}; показано {len(data['items'])}. "
               "Контрольной группе не звоним.")
    if not data["items"]:
        st.warning("Очередь пуста. Без согласия на рассылку рекомендации получают статус hold_no_consent.")
        return
    df = pd.DataFrame(data["items"])
    st.dataframe(df[["rec_id", "patient_id", "priority", "rule_code", "message", "explanation"]],
                 hide_index=True, width="stretch")
    st.subheader("Отметить результат контакта")
    rec_id = st.selectbox("Рекомендация", df["rec_id"])
    event = st.selectbox("Результат", ["contacted", "booked", "call_later", "no_answer", "declined"])
    if st.button("Сохранить"):
        api("POST", f"/recommendations/{rec_id}/events", json={"event_type": event})
        st.success("Сохранено. Отказ ставит пациенту «не беспокоить».")


def quality() -> None:
    st.header("Качество данных")
    q = api("GET", "/analytics/quality")
    quarantine = q.pop("quarantine")
    st.dataframe(pd.DataFrame(q.items(), columns=["показатель", "значение"]), hide_index=True)
    st.subheader("Карантин")
    if quarantine:
        st.dataframe(pd.DataFrame(quarantine), hide_index=True)
    else:
        st.write("Пусто.")


st.sidebar.title("Ильфа")
st.session_state["role"] = st.sidebar.selectbox("Роль", ["admin", "marketer", "analyst", "doctor", "head"])
st.session_state["token"] = st.sidebar.text_input("Токен API", os.getenv("ILFA_API_TOKEN", ""), type="password")
page = st.sidebar.radio("Раздел", ["Обзор", "Карточка пациента", "Очередь задач", "Качество данных"])
{"Обзор": overview, "Карточка пациента": patient_card, "Очередь задач": queue, "Качество данных": quality}[page]()