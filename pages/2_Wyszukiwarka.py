"""Widok wyszukiwarki i porównania rankingów."""

from __future__ import annotations

import streamlit as st

from edt.ui.search_view import render_search_page
from edt.ui.state import get_services

st.set_page_config(page_title="Wyszukiwarka", page_icon="🔎", layout="wide")
render_search_page(get_services())
