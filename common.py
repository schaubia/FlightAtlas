"""Общи данни и карта за двете страници (редовни линии и чартъри)."""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

DATA = Path(__file__).parent / "data"
ORIGINS = {
    "SOF": {"name": "София", "lat": 42.695, "lon": 23.406},
    "BOJ": {"name": "Бургас", "lat": 42.570, "lon": 27.515},
    "VAR": {"name": "Варна", "lat": 43.232, "lon": 27.825},
    "PDV": {"name": "Пловдив", "lat": 42.068, "lon": 24.851},
}
REGIONS = {"eu": "Европа", "me": "Турция и Близкия изток", "af": "Африка", "as": "Азия"}
REGION_RGB = {"eu": [255, 122, 89], "me": [79, 209, 197], "af": [255, 216, 74], "as": [180, 140, 255]}
UNKNOWN = "Неуточнен превозвач"
SOURCES = ("Маршрути и авиокомпании: таблиците „Airlines and destinations“ в Wikipedia (10–12.2026); "
           "за София и разписанието на летището (AeroCorner, 11.10.2026). Седмични честоти има само за София.")


def origin() -> str:
    """Избраното летище за тръгване (избира се в страничната лента, в app.py)."""
    return st.session_state.get("origin", "SOF")


def km(lat1, lon1, lat2, lon2) -> int:
    p1, l1, p2, l2 = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin((l2 - l1) / 2) ** 2
    return round(6371 * 2 * math.asin(math.sqrt(h)))


@st.cache_data
def load_all() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    airports = pd.read_csv(DATA / "airports.csv")
    airports["region_name"] = airports["region"].map(REGIONS)
    return airports, pd.read_csv(DATA / "routes.csv"), pd.read_csv(DATA / "route_airlines.csv")


def load_raw(org: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Маршрутите (с координати и разстояние) и връзките с авиокомпаниите за едно летище."""
    org = org or origin()
    airports, routes, links = load_all()
    o = ORIGINS[org]
    r = routes[routes["origin"] == org].merge(airports, on="iata")
    r["distance_km"] = [km(o["lat"], o["lon"], a, b) for a, b in zip(r["lat"], r["lon"])]
    return r.drop(columns="origin"), links[links["origin"] == org].drop(columns="origin")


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
    o = ORIGINS[origin()]
    m["src_lon"], m["src_lat"] = o["lon"], o["lat"]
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
    hub = pdk.Layer("ScatterplotLayer", pd.DataFrame([o]), get_position=["lon", "lat"],
                    get_fill_color=[255, 255, 255], get_radius=30000, radius_min_pixels=6)
    tooltip = {"html": "<b>{city}</b> ({iata})<br/>{country}<br/>{airlines}<br/>"
                       "Полета/седм.: {weekly_txt} · {distance_km} км" + extra_tooltip,
               "style": {"backgroundColor": "#0b1b2c", "color": "white", "fontSize": "13px", "maxWidth": "320px"}}
    zoom = 2.6 if len(f) and f["distance_km"].max() < 4500 else 1.6
    view = pdk.ViewState(latitude=47, longitude=12, zoom=zoom)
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
