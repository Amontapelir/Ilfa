"""ROI-калькулятор: те же формулы, что в scripts/roi.py (ilfa.economics).

Значения по умолчанию — из аудита или помечены как допущения (гипотезы для пилота).
"""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pandas as pd
import streamlit as st

from ilfa.economics import RoiParams, calc, scenarios

st.set_page_config(page_title="ROI-калькулятор", layout="wide")
st.header("ROI-калькулятор кампании")
st.caption("Факты аудита: размер сегмента и средний чек. Всё остальное — допущения, их проверяет пилот. "
           "80% в тесте — рассылка после пилота с постоянным контролем 20%; сам пилот делится 50/50.")


def dec(x: float) -> Decimal:
    return Decimal(str(round(x, 4)))


def fmt(x: Decimal) -> str:
    return f"{x:,.0f}".replace(",", " ")


d = RoiParams()
with st.sidebar:
    n = st.slider("Пациентов в сегменте (факт: без визита > 180 дней — 618)", 50, 3000, d.n_segment)
    reachable = st.slider("Доступны для контакта (допущение)", 0.1, 1.0, float(d.reachable_share), 0.05)
    test = st.slider("Доля тестовой группы (допущение)", 0.1, 1.0, float(d.test_share), 0.05)
    pilot = st.checkbox("Пилот 50/50 (как control_share в rules.yaml)", value=False)
    visits = st.slider("Визитов на вернувшегося (допущение)", 1.0, 5.0, float(d.visits_per_returned), 0.1)
    check = st.number_input("Средний чек, ₽ (факт: медиана платного дня)", 1000, 100000, int(d.avg_check), 500)
    margin = st.slider("Маржа (допущение)", 0.1, 0.8, float(d.margin), 0.05)
    contact = st.number_input("Стоимость контакта, ₽ (допущение)", 0, 2000, int(d.contact_cost), 10)
    launch = st.number_input("Стоимость запуска, ₽ (допущение)", 0, 500000, int(d.launch_cost), 5000)
    uplift = st.slider("Прирост конверсии, п.п. (гипотеза пилота)", 0.0, 20.0, float(d.uplift * 100), 0.5)

p = RoiParams(n, dec(reachable), dec(0.5) if pilot else dec(test), dec(visits), Decimal(check),
              dec(margin), Decimal(contact), Decimal(launch), dec(uplift / 100))
mine = calc(p)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Тестовая группа", f"{mine.n_test} чел.")
c2.metric("Вернулись дополнительно", f"{mine.delta_n:.1f}")
c3.metric("ROI", "—" if mine.roi is None else f"{mine.roi * 100:.0f}%")
c4.metric("Безубыточный прирост", "—" if mine.breakeven_uplift is None else f"{mine.breakeven_uplift * 100:.1f} п.п.")

rows = [{"Сценарий": name, "ΔN": f"{r.delta_n:.1f}", "ΔR, ₽": fmt(r.delta_revenue),
         "ΔGM, ₽": fmt(r.delta_margin), "C, ₽": fmt(r.cost),
         "ROI": "—" if r.roi is None else f"{r.roi * 100:.0f}%"} for name, r in scenarios(p).items()]
st.table(pd.DataFrame(rows))

curve = pd.DataFrame({"прирост, п.п.": [x / 2 for x in range(0, 41)]})
curve["ROI, %"] = [float(calc(replace(p, uplift=dec(x / 100))).roi * 100) for x in curve["прирост, п.п."]]
st.line_chart(curve.set_index("прирост, п.п."))
st.caption("ΔN = N_тест × прирост; ΔR = ΔN × визиты × чек; ΔGM = ΔR × маржа; C = N_тест × контакт + запуск; "
           "ROI = (ΔGM − C) / C. Один проход по накопленной базе, не ежемесячный доход.")
