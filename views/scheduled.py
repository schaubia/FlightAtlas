"""Редовни линии: само утвърдените дестинации на авиокомпаниите (без чартъри)."""
from __future__ import annotations

from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

import prices
from common import ORIGINS, REGIONS, SOURCES, build, load_raw, origin, route_map, route_table

WEEKDAYS = ["Пон", "Вто", "Сря", "Чет", "Пет", "Съб", "Нед"]

ORG = origin()
ORG_NAME = ORIGINS[ORG]["name"]
routes, _ = load_raw()
R, links = build("scheduled")

# ---------- странична лента: филтри ----------
st.sidebar.header("Филтри")
reg_pick = st.sidebar.multiselect("Регион", list(REGIONS.values()), default=list(REGIONS.values()))
air_pick = st.sidebar.multiselect("Авиокомпании", sorted(links["airline"].unique()), placeholder="Всички")
show_seasonal = st.sidebar.toggle("Включи сезонните линии", value=True)

f = R[R["region_name"].isin(reg_pick)]
if air_pick:
    f = f[f["iata"].isin(set(links.loc[links["airline"].isin(air_pick), "iata"]))]
if not show_seasonal:
    f = f[~f["only_seasonal"]]
st.sidebar.caption(SOURCES)

# ---------- заглавие ----------
st.title(f"✈️ Директни полети от {ORG_NAME}")
st.caption("Редовни линии на авиокомпаниите. Чартърите са на отделната страница „Чартъри“.")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Дестинации", len(f))
c2.metric("Държави", f["country"].str.split("/").str[0].nunique())
c3.metric("Авиокомпании", links[links["iata"].isin(f["iata"])]["airline"].nunique())
if len(f):
    far = f.loc[f["distance_km"].idxmax()]
    c4.metric("Най-далечна", f"{far['city']}", f"{far['distance_km']:,} км".replace(",", " "), delta_color="off")

tab_map, tab_air, tab_search, tab_stats = st.tabs(["🗺️ Карта", "🛫 Авиокомпании", "🔎 Търсене на цени", "📊 Статистика на цените"])

# ---------- 1. Карта ----------
with tab_map:
    route_map(f)
    route_table(f, key="q_sched")

# ---------- 2. Авиокомпании ----------
with tab_air:
    L = links[links["iata"].isin(f["iata"])].merge(routes[["iata", "city", "country", "distance_km"]], on="iata")
    if L.empty:
        st.info("Няма маршрути при тези филтри.")
    else:
        per = (L.groupby("airline")
                .agg(routes=("iata", "nunique"), seasonal=("seasonal", "sum"), countries=("country", "nunique"),
                     avg_km=("distance_km", "mean"))
                .reset_index().sort_values("routes", ascending=False))
        per["year_round"] = per["routes"] - per["seasonal"]
        long = per.melt(id_vars="airline", value_vars=["year_round", "seasonal"], var_name="type", value_name="n")
        long["type"] = long["type"].map({"year_round": "Целогодишни", "seasonal": "Сезонни"})
        chart = (alt.Chart(long).mark_bar()
                 .encode(y=alt.Y("airline:N", sort=per["airline"].tolist(), title=None),
                         x=alt.X("n:Q", title=f"Брой дестинации от {ORG_NAME}"),
                         color=alt.Color("type:N", title=None, scale=alt.Scale(range=["#ff7a59", "#ffc2ad"])),
                         tooltip=["airline", "type", "n"])
                 .properties(height=max(300, 22 * len(per))))
        st.altair_chart(chart, width="stretch")

        st.subheader("Конкуренция по маршрути")
        st.caption("Маршрутите с повече от една компания обикновено имат по-добри цени.")
        comp = f[f["n_airlines"] >= 2].sort_values("n_airlines", ascending=False)[["city", "iata", "n_airlines", "airlines"]]
        st.dataframe(comp, hide_index=True, width="stretch",
                     column_config={"city": "Град", "iata": "Код", "n_airlines": "Брой компании",
                                    "airlines": st.column_config.TextColumn("Авиокомпании", width="large")})

        st.subheader("Дестинации на една компания")
        pick = st.selectbox("Авиокомпания", per["airline"].tolist())
        one = L[L["airline"] == pick].sort_values("distance_km")
        st.dataframe(one[["city", "iata", "country", "distance_km", "seasonal"]], hide_index=True,
                     width="stretch",
                     column_config={"city": "Град", "iata": "Код", "country": "Държава",
                                    "distance_km": st.column_config.NumberColumn("км", format="%d"),
                                    "seasonal": "Сезонна"})

# ---------- 3. Търсене на цени ----------
con = prices.connect()

with tab_search:
    st.markdown(
        "Цените се взимат на живо от **Google Flights** (библиотека `fast-flights`), само за **директни** "
        f"еднопосочни полети от {ORG_NAME}, 1 възрастен, икономична класа. Всеки резултат се пази в `data/prices.db`, "
        "така че колкото повече търсиш, толкова по-богата става статистиката."
    )
    opts = f.sort_values("city").apply(lambda r: f"{r['city']} ({r['iata']})", axis=1).tolist()
    dest = st.multiselect("Дестинации", opts, max_selections=15, placeholder="Избери до 15")
    a, b, c = st.columns(3)
    d_from = a.date_input("От дата", date.today() + timedelta(days=14), min_value=date.today())
    d_to = b.date_input("До дата", date.today() + timedelta(days=42), min_value=date.today())
    step = c.selectbox("През колко дни", [1, 3, 7, 14], index=2, format_func=lambda x: f"на {x} дни")
    pause = st.slider("Пауза между заявките (сек.)", 1.0, 10.0, 3.0, 0.5,
                      help="По-дългата пауза намалява риска Google временно да блокира търсенето.")

    dates = []
    d = d_from
    while d <= d_to:
        dates.append(d)
        d += timedelta(days=step)
    pairs = [(o.split("(")[-1].strip(")"), dd) for o in dest for dd in dates]
    st.caption(f"Ще бъдат направени {len(pairs)} заявки ≈ {len(pairs) * (pause + 2) / 60:.1f} мин.")

    if st.button("🔎 Търси цени", type="primary", disabled=not pairs):
        bar = st.progress(0.0, text="Започвам…")
        res = prices.scan(ORG, pairs, con, pause_s=pause,
                          on_step=lambda i, n, x, y: bar.progress(i / n, text=f"{i}/{n} · {x} · {y:%d.%m}"))
        bar.empty()
        st.success(f"Готово: записани {res['saved']} полета; {res['ok']} търсения с резултат, {res['empty']} без директен полет.")
        if res["errors"]:
            with st.expander(f"Грешки ({len(res['errors'])})"):
                st.code("\n".join(res["errors"]))

    with st.expander("Внос на собствени цени от CSV"):
        st.caption("Колони: flight_date (YYYY-MM-DD), iata, price; по избор airline, currency.")
        up = st.file_uploader("CSV файл", type="csv")
        if up is not None and st.button("Внеси"):
            try:
                st.success(f"Внесени {prices.import_csv(up, con)} реда.")
            except Exception as e:
                st.error(str(e))

# ---------- 4. Статистика ----------
with tab_stats:
    P = prices.load(con)
    if not P.empty:
        P = P[P["origin"].fillna("SOF") == ORG]
    if P.empty:
        st.info(f"Още няма събрани цени от {ORG_NAME}. Пусни търсене в раздела „Търсене на цени“ или внеси CSV.")
    else:
        P = P.merge(routes[["iata", "city", "country", "region", "distance_km"]], on="iata", how="left")
        P = P[P["iata"].isin(f["iata"])]
        curs = P["currency"].dropna().unique().tolist()
        cur = st.selectbox("Валута", curs, index=curs.index("EUR") if "EUR" in curs else 0) if len(curs) > 1 else (curs[0] if curs else "")
        if cur:
            P = P[P["currency"] == cur]
        # последната известна цена за всеки конкретен полет (дата + компания + час)
        latest = P.sort_values("searched_at").drop_duplicates(["iata", "flight_date", "airline", "departure"], keep="last")
        latest["per100"] = latest["price"] / latest["distance_km"] * 100
        latest["weekday"] = latest["flight_date"].dt.weekday.map(lambda i: WEEKDAYS[i])

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Записани цени", len(P))
        k2.metric("Маршрути с цени", latest["iata"].nunique())
        cheapest = latest.loc[latest["price"].idxmin()]
        k3.metric("Най-евтин полет", f"{cheapest['price']:.0f} {cur}", f"{cheapest['city']} · {cheapest['flight_date']:%d.%m}", delta_color="off")
        k4.metric("Медиана", f"{latest['price'].median():.0f} {cur}")

        st.subheader("Цени по дестинация")
        by_dest = (latest.groupby(["city", "iata"])
                   .agg(min=("price", "min"), median=("price", "median"), max=("price", "max"),
                        per100=("per100", "median"), n=("price", "size"), km=("distance_km", "first"))
                   .reset_index().sort_values("median"))
        st.dataframe(by_dest, hide_index=True, width="stretch",
                     column_config={"city": "Град", "iata": "Код",
                                    "min": st.column_config.NumberColumn(f"Мин. {cur}", format="%.0f"),
                                    "median": st.column_config.NumberColumn(f"Медиана {cur}", format="%.0f"),
                                    "max": st.column_config.NumberColumn(f"Макс. {cur}", format="%.0f"),
                                    "per100": st.column_config.NumberColumn(f"{cur} на 100 км", format="%.1f"),
                                    "n": "Брой цени", "km": st.column_config.NumberColumn("км", format="%d")})

        left, right = st.columns(2)
        with left:
            st.markdown("**Цена спрямо разстоянието**")
            sc = (alt.Chart(latest).mark_circle(size=70, opacity=.7)
                  .encode(x=alt.X("distance_km:Q", title="Разстояние, км"),
                          y=alt.Y("price:Q", title=f"Цена, {cur}"),
                          color=alt.Color("airline:N", title="Компания"),
                          tooltip=["city", "airline", alt.Tooltip("flight_date:T", format="%d.%m.%Y"), "price"]))
            st.altair_chart(sc + sc.transform_regression("distance_km", "price").mark_line(color="#888"), width="stretch")
        with right:
            st.markdown("**Медианна цена по ден от седмицата**")
            wd = latest.groupby("weekday", as_index=False)["price"].median()
            st.altair_chart(alt.Chart(wd).mark_bar(color="#ff7a59")
                            .encode(x=alt.X("weekday:N", sort=WEEKDAYS, title=None),
                                    y=alt.Y("price:Q", title=f"Медиана, {cur}"), tooltip=["weekday", "price"]),
                            width="stretch")

        st.markdown("**Авиокомпании: медианна цена на 100 км** (по-ниско = по-изгодно)")
        al = (latest.groupby("airline").agg(per100=("per100", "median"), n=("price", "size")).reset_index()
              .sort_values("per100"))
        st.altair_chart(alt.Chart(al).mark_bar(color="#4fd1c5")
                        .encode(y=alt.Y("airline:N", sort=al["airline"].tolist(), title=None),
                                x=alt.X("per100:Q", title=f"{cur} на 100 км"), tooltip=["airline", "per100", "n"]),
                        width="stretch")

        st.subheader("Една дестинация във времето")
        dsel = st.selectbox("Дестинация", by_dest.apply(lambda r: f"{r['city']} ({r['iata']})", axis=1).tolist())
        code = dsel.split("(")[-1].strip(")")
        one = latest[latest["iata"] == code]
        st.altair_chart(alt.Chart(one).mark_line(point=True)
                        .encode(x=alt.X("flight_date:T", title="Дата на полета"),
                                y=alt.Y("min(price):Q", title=f"Най-ниска цена, {cur}"),
                                color=alt.Color("airline:N", title="Компания"),
                                tooltip=[alt.Tooltip("flight_date:T", format="%d.%m.%Y"), "airline", "min(price)"]),
                        width="stretch")
        hist = P[P["iata"] == code]
        if hist["searched_at"].dt.date.nunique() > 1:
            st.markdown("**Как се е променяла цената между търсенията** (за едни и същи дати на полет)")
            st.altair_chart(alt.Chart(hist).mark_line(point=True)
                            .encode(x=alt.X("searched_at:T", title="Дата на търсене"),
                                    y=alt.Y("min(price):Q", title=f"Мин. цена, {cur}"),
                                    color=alt.Color("flight_date:T", title="Полет на", timeUnit="yearmonthdate")),
                            width="stretch")

        with st.expander("Всички записани цени"):
            st.dataframe(P.sort_values("searched_at", ascending=False), hide_index=True, width="stretch")
