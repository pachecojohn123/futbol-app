from __future__ import annotations
import streamlit as st, pandas as pd, plotly.express as px
from .constants import *
from .transform import ensure_columns, apply_filters, kpis_team, per_player_agg

def inject_css():
    st.markdown("""
    <style>
    .kpi-card{padding:1rem;border-radius:1rem;background:var(--secondary-background-color);}
    .muted{opacity:.85}.metric{font-size:2rem;font-weight:700;}.sub{font-size:.9rem}
    </style>
    """, unsafe_allow_html=True)

def sidebar_filters(df: pd.DataFrame | None):
    st.sidebar.subheader("Filters")
    filters = st.session_state.get("filters", {})
    if df is None or df.empty:
        st.sidebar.info("Load a valid daily_cache.csv.gz to enable filters.")
        st.session_state["filters"] = filters
        return
    df = ensure_columns(df)
    min_d = pd.to_datetime(df[DATE_COL].min()) if df[DATE_COL].notna().any() else None
    max_d = pd.to_datetime(df[DATE_COL].max()) if df[DATE_COL].notna().any() else None
    date_range = st.sidebar.date_input("Date range", value=(min_d, max_d))
    teams = sorted([x for x in df[TEAM_COL].dropna().unique()]) if TEAM_COL in df else []
    team_sel = st.sidebar.multiselect("Team", options=teams, default=teams)
    sess_types = sorted([x for x in df[SESSION_TYPE].dropna().unique()]) if SESSION_TYPE in df else []
    sess_sel = st.sidebar.multiselect("Session types", options=sess_types, default=sess_types)
    name_key = PLAYER_NAME if PLAYER_NAME in df.columns else PLAYER_ID
    players = sorted([x for x in df[name_key].dropna().unique()])
    player_sel = st.sidebar.multiselect("Players", options=players)
    st.sidebar.write("—"); st.sidebar.caption("Advanced")
    st.sidebar.text_input("Notes file", value=st.session_state.get("notes_path", "coach_notes.json"), key="notes_path")
    filters.update({
        "date_range": date_range if isinstance(date_range, (list, tuple)) else (None, None),
        "teams": team_sel, "session_types": sess_sel, "players": player_sel,
    })
    st.session_state["filters"] = filters

def empty_state():
    st.info("""
    **No data found.**
    • Confirm `daily_cache.csv.gz` exists in the project root
    • Or set a custom path in sidebar → *Cache file path*

    **Expected columns (examples)**
    `date, player_id, player_name, session_id, session_type, minutes, distance_m, high_speed_distance_m, sprints, accelerations, decelerations, max_speed_kmh, acute_load, chronic_load, ratio_acwr, rpe, wellness_sleep, wellness_soreness, availability_status, team, position, opponent, match_result, heart_rate_avg, heart_rate_max`
    """)

def home_hero(df: pd.DataFrame):
    df = ensure_columns(df)
    f = apply_filters(df, st.session_state.get("filters", {}))
    k = kpis_team(f)
    c1, c2, c3, c4, c5 = st.columns(5)
    with c1: kpi("Players", f"{k['players']}")
    with c2: kpi("Sessions", f"{k['sessions']}")
    with c3: kpi("Minutes", f"{k['minutes']:,}")
    with c4: kpi("Distance (km)", f"{k['distance_km']}")
    with c5: kpi("Avg Max Speed", f"{k['avg_max_speed']} km/h", sub=f"ACWR>1.5: {k['acwr_high']}")
    st.write("")
    left, right = st.columns([2,1])
    with left:
        if f[DATE_COL].notna().any():
            ts = f.sort_values(DATE_COL)
            if "distance_m" in ts:
                fig = px.line(ts, x=DATE_COL, y="distance_m", color=SESSION_TYPE, title="Team Distance Over Time")
                st.plotly_chart(fig, use_container_width=True)
    with right:
        if "ratio_acwr" in f:
            fig2 = px.histogram(f, x="ratio_acwr", nbins=30, title="ACWR Distribution")
            st.plotly_chart(fig2, use_container_width=True)
    st.write(""); st.subheader("Top 5 — Sprints")
    if "sprints" in f and PLAYER_NAME in f:
        top = (f.groupby(PLAYER_NAME, dropna=False)["sprints"].sum()
                 .sort_values(ascending=False).head(5).reset_index())
        fig3 = px.bar(top, x="sprints", y=PLAYER_NAME, orientation="h")
        st.plotly_chart(fig3, use_container_width=True)

def quick_links():
    st.write("")
    st.markdown("""
    **Jump to:**  
    - ▶️ *Overview* (this page)  
    - 👤 *Players*  
    - 📆 *Sessions*  
    - ❤️ *Wellness & Availability*  
    - 📝 *Coach Notes*
    """)

def kpi(title: str, metric: str, sub: str | None = None):
    with st.container(border=True):
        st.markdown(
            "<div class='kpi-card'><div class='sub'>{}</div><div class='metric'>{}</div>{}</div>".format(
                title, metric, f"<div class='sub muted'>{sub}</div>" if sub else ""
            ),
            unsafe_allow_html=True,
        )
