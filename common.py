"""Общи данни и карта за двете страници (редовни линии и чартъри)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

DATA = Path(__file__).parent / "data"
SOF = {"lat": 42.695, "lon": 23.406}
REGIONS = {"eu": "Европа", "me": "Турция и Близкия изток", "af": "Африка", "as": "Азия"}
REGION_RGB = {"eu": [255, 122, 89], "me": [79, 209, 197], "af": [255, 216, 74], "as": [180, 140, 255]}
UNKNOWN = "Неуточнен превозвач"
SOURCES = ("Маршрути и авиокомпании: разписание на летище София (AeroCorner, 11.10.2026) "
           "и таблицата „Airlines and destinations“ в Wikipedia (12.2026). Честотите са седмични, по разписанието от октомври.")


@st.cache_data
def load_raw() -> tuple[pd.DataFrame, pd.DataFrame]:
    routes = pd.read_csv(DATA / "routes.csv")
    links = pd.read_csv(DATA / "route_airlines.csv")
    routes["region_name"] = routes["region"].map(REGIONS)
    return routes, links


def build(kind: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """kind='scheduled' -> само редовни (утвърдени) линии на авиокомпаниите;
    kind='charter'   -> чартъри + линии без уточнен превозвач.
    Връща (маршрути с колона airlines, връзки маршрут–компания)."""
    routes, links = load_raw()
    if kind == "scheduled":
        lk = links[~links["charter"]].copy()
        r = routes[routes["iata"].isin(lk["iata"])].copy()
    else:
        lk = links[links["charter"]].copy()
        unknown = routes.loc[~routes["iata"].isin(links["iata"]), "iata"]
        lk = pd.concat([lk, pd.DataFrame({"iata": unknown, "airline": UNKNOWN, "seasonal": True, "charter": True})])
        r = routes[routes["iata"].isin(lk["iata"])].copy()

    lk["label"] = lk["airline"] + lk["seasonal"].map({True: " (сезонно)", False: ""})
    agg = lk.groupby("iata").agg(airlines=("label", lambda s: ", ".join(sorted(s))),
                                 n_airlines=("airline", "nunique"),
                                 only_seasonal=("seasonal", "all")).reset_index()
    return r.merge(agg, on="iata"), lk


def route_map(f: pd.DataFrame, extra_tooltip: str = "") -> None:
    m = f.copy()
    m["src_lon"], m["src_lat"] = SOF["lon"], SOF["lat"]
    m["color"] = m["region"].map(REGION_RGB)
    w = m["weekly_flights"].fillna(1) ** 0.5
    m["width"] = 1 + w * 0.6
    m["radius"] = 15000 + w * 9000
    m["weekly_txt"] = m["weekly_flights"].apply(lambda x: "—" if pd.isna(x) else f"{int(x)}")

    arcs = pdk.Layer("ArcLayer", m, get_source_position=["src_lon", "src_lat"], get_target_position=["lon", "lat"],
                     get_source_color=[255, 255, 255, 160], get_target_color="color", get_width="width",
                     great_circle=True, pickable=True, auto_highlight=True)
    dots = pdk.Layer("ScatterplotLayer", m, get_position=["lon", "lat"], get_fill_color="color",
                     get_radius="radius", radius_min_pixels=3, radius_max_pixels=12, pickable=True, auto_highlight=True)
    hub = pdk.Layer("ScatterplotLayer", pd.DataFrame([SOF]), get_position=["lon", "lat"],
                    get_fill_color=[255, 255, 255], get_radius=30000, radius_min_pixels=6)
    tooltip = {"html": "<b>{city}</b> ({iata})<br/>{country}<br/>{airlines}<br/>"
                       "Полета/седм.: {weekly_txt} · {distance_km} км" + extra_tooltip,
               "style": {"backgroundColor": "#0b1b2c", "color": "white", "fontSize": "13px", "maxWidth": "320px"}}
    zoom = 2.6 if len(f) and f["distance_km"].max() < 4500 else 1.6
    view = pdk.ViewState(latitude=44, longitude=20, zoom=zoom)
    st.pydeck_chart(pdk.Deck(layers=[arcs, dots, hub], initial_view_state=view, tooltip=tooltip, map_style="dark"),
                    width="stretch", height=600)
    st.caption("🟠 Европа · 🟢 Турция и Близкия изток · 🟡 Африка · 🟣 Азия. Дебелината на линията показва честотата.")


def route_table(f: pd.DataFrame, key: str) -> None:
    q = st.text_input("Търси в списъка", placeholder="град, държава, код или авиокомпания", key=key)
    tbl = f[["city", "iata", "country", "region_name", "airlines", "weekly_flights", "distance_km"]]
    if q:
        tbl = tbl[tbl.apply(lambda r: q.lower() in " ".join(map(str, r.values)).lower(), axis=1)]
    st.dataframe(
        tbl.sort_values("weekly_flights", ascending=False), hide_index=True, width="stretch",
        column_config={
            "city": "Град", "iata": "Код", "country": "Държава", "region_name": "Регион",
            "airlines": st.column_config.TextColumn("Авиокомпании", width="large"),
            "weekly_flights": st.column_config.NumberColumn("Полета/седм.", format="%d"),
            "distance_km": st.column_config.NumberColumn("Разстояние, км", format="%d"),
        },
    )
