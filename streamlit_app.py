"""Директни полети от София — карта, авиокомпании и статистики за цените.

Стартиране:  streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="Директни полети от София", page_icon="✈️", layout="wide")

from common import ORIGINS

st.sidebar.selectbox("Летище за тръгване", list(ORIGINS), key="origin",
                     format_func=lambda c: f"{ORIGINS[c]['name']} ({c})")

pg = st.navigation([
    st.Page("views/scheduled.py", title="Редовни линии", icon="✈️", default=True),
    st.Page("views/charters.py", title="Чартъри", icon="🏝️"),
    st.Page("views/recommend.py", title="Препоръки", icon="🎯"),
])
pg.run()
