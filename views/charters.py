"""Чартъри и линии без уточнен превозвач — отделно от редовните линии."""
from __future__ import annotations

import streamlit as st

from common import ORIGINS, REGIONS, SOURCES, UNKNOWN, build, origin, route_map, route_table

R, links = build("charter")
SCHED, _ = build("scheduled")
ORG_NAME = ORIGINS[origin()]["name"]

st.sidebar.header("Филтри")
reg_pick = st.sidebar.multiselect("Регион", list(REGIONS.values()), default=list(REGIONS.values()), key="reg_ch")
kinds = st.sidebar.radio("Покажи", ["Всички", "Само с известен превозвач", "Само неуточнени"], key="kind_ch")
st.sidebar.caption(SOURCES)

f = R[R["region_name"].isin(reg_pick)]
known = set(links.loc[links["airline"] != UNKNOWN, "iata"])
if kinds == "Само с известен превозвач":
    f = f[f["iata"].isin(known)]
elif kinds == "Само неуточнени":
    f = f[~f["iata"].isin(known)]

st.title(f"🏝️ Чартърни полети от {ORG_NAME}")
st.caption(
    "Чартъри на туроператори и линии, за които разписанието не посочва авиокомпания (най-често ваканционни чартъри). "
    "Обикновено са сезонни, билетите често се продават само в пакет с хотел и не се появяват в Google Flights."
)
c1, c2, c3 = st.columns(3)
c1.metric("Дестинации", len(f))
c2.metric("Държави", f["country"].str.split("/").str[0].nunique())
c3.metric("С известен превозвач", int(f["iata"].isin(known).sum()))

route_map(f)
route_table(f, key="q_ch")
both = sorted(set(f["city"]) & set(SCHED.loc[SCHED["iata"].isin(f["iata"]), "city"]))
if both:
    st.info(f"{', '.join(both)} имат и редовни полети. Тук са показани само чартърните им превозвачи; "
            "редовните са на основната страница.")
elif R.empty:
    st.info(f"За {ORG_NAME} няма чартъри в данните.")
