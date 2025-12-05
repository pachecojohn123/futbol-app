import streamlit as st
from src.brand import inject_brand, inject_css, sidebar_header
from src.data_loader import load_master

inject_brand()  # keep styling persistent when switching pages
inject_css()
sidebar_header()

st.title("Wellness & Availability")
st.title("UNDER CONSTRUCTIONCONSTRUCTION🔨")

