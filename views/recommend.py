"""Препоръки: kNN върху характеристиките на дестинациите (редовни линии от избраното летище)."""
from __future__ import annotations

import streamlit as st

import prices
import recommender as rec
from common import ORIGINS, REGIONS, build, origin, route_map

ORG = origin()
ORG_NAME = ORIGINS[ORG]["name"]
R, links = build("scheduled")

P = prices.load(prices.connect())
if not P.empty:
    P = P[P["origin"].fillna("SOF") == ORG]
F = rec.features(R, links, P)

st.title(f"🎯 Препоръки от {ORG_NAME}")
st.caption(
    "Модел k-най-близки съседи (kNN) върху признаци на всяка дестинация: разстояние, море/град, регион, "
    "брой компании, дял нискотарифни, сезонност, честота"
    + (" и медианна цена на 100 км от събраните цени." if "price100" in F else
       ". Когато събереш цени за поне 5 дестинации, моделът ще ползва и тях.")
)
if len(F) < 4:
    st.info(f"От {ORG_NAME} има твърде малко редовни линии за смислени препоръки.")
    st.stop()

label = lambda c: f"{R.set_index('iata').at[c, 'city']} ({c})"
mode = st.radio("Как да препоръчам?", ["Подобни на места, които харесвам", "По моите предпочитания"], horizontal=True)

if mode.startswith("Подобни"):
    liked = st.multiselect("Места, които харесваш или където си била", sorted(F.index, key=label),
                           format_func=label, placeholder="Избери 1–5 дестинации")
    if not liked:
        st.info("Избери поне една дестинация.")
        st.stop()
    profile = rec.profile_from_liked(F, liked)
    exclude = set(liked)
    weights = None
else:
    a, b = st.columns(2)
    with a:
        km = st.slider("Желано разстояние, км", 300, int(R["distance_km"].max()), 1500, 100,
                       help="≈ 800 км на час полет")
        sea = st.select_slider("Тип", ["град", "без значение", "море"], "без значение", disabled="sea" not in F,
                               help=None if "sea" in F else "От това летище няма редовни линии до морски курорти")
        reg = st.selectbox("Регион", ["Без значение"] + [REGIONS[r] for r in sorted(set(R["region"]))])
    with b:
        lowcost = st.slider("Нискотарифни компании", 0.0, 1.0, 0.7, help="0 = не държа, 1 = само нискотарифни")
        yearround = st.slider("Целогодишна линия", 0.0, 1.0, 0.5, help="1 = искам да лети и през зимата")
        busy = st.slider("Много полети и конкуренция", 0.0, 1.0, 0.5,
                         help="Повече компании и полети обикновено значат по-гъвкави дати и по-ниски цени")
        cheap = st.slider("Ниска цена на км", 0.0, 1.0, 0.5, disabled="price100" not in F)
    region = None if reg == "Без значение" else {v: k for k, v in REGIONS.items()}[reg]
    profile = rec.profile_from_prefs(F, km=km, sea={"град": 0.0, "без значение": F["sea"].mean() if "sea" in F else 0.0, "море": 1.0}[sea],
                                     lowcost=lowcost, yearround=yearround, busy=busy, cheap=cheap, region=region)
    exclude = None
    # По-голяма тежест на изрично зададените неща
    weights = {"log_km": 2.0, "sea": 1.0 if sea == "без значение" else 2.0}
    if region:
        weights.update({f"reg_{r}": 2.0 for r in ["eu", "me", "af", "as"]})

k = st.slider("Брой препоръки", 3, 15, 8)
out = rec.recommend(F, profile, k=k, exclude=exclude, weights=weights)
out = out.merge(R[["iata", "city", "country", "airlines", "distance_km"]], on="iata")

route_map(R[R["iata"].isin(out["iata"])])
st.dataframe(
    out[["city", "iata", "country", "similarity", "why", "airlines", "distance_km"]],
    hide_index=True, width="stretch",
    column_config={
        "city": "Град", "iata": "Код", "country": "Държава",
        "similarity": st.column_config.ProgressColumn("Сходство", min_value=0, max_value=1, format="%.2f"),
        "why": "Най-близо по", "airlines": st.column_config.TextColumn("Авиокомпании", width="large"),
        "distance_km": st.column_config.NumberColumn("км", format="%d"),
    },
)

with st.expander("Как работи (признаците на всяка дестинация)"):
    st.markdown(
        "1. Всяка дестинация е ред с числа (таблицата по-долу).\n"
        "2. Числата се стандартизират: от всяка колона се вади средното и се дели на стандартното отклонение, "
        "за да не доминира разстоянието само защото е в хиляди.\n"
        "3. Профилът ти е средното на харесаните места или „идеалната“ дестинация от плъзгачите.\n"
        "4. Препоръките са местата с най-голямо косинусово сходство с профила (1 = същата посока, 0 = нищо общо)."
    )
    st.dataframe(F.round(2).rename(columns=rec.LABELS), width="stretch")
