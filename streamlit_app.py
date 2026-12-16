"""Директни полети от София — карта, авиокомпании и статистики за цените.

Стартиране:  streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="Директни полети от София", page_icon="✈️", layout="wide")

pg = st.navigation([
    st.Page("views/scheduled.py", title="Редовни линии", icon="✈️", default=True),
    st.Page("views/charters.py", title="Чартъри", icon="🏝️"),
])
pg.run()
