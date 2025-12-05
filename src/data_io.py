from __future__ import annotations
import os, json
import pandas as pd
import streamlit as st
from dateutil import parser
from .constants import DATE_COL

@st.cache_resource(show_spinner=False)
def _load_notes(notes_path: str) -> dict:
    if not os.path.exists(notes_path): return {}
    try:
        with open(notes_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

@st.cache_data(show_spinner=True)
def _read_cache(path: str) -> pd.DataFrame | None:
    if not os.path.exists(path): return None
    try:
        df = pd.read_csv(path)

        # ---- Auto-rename Phase 0 -> Phase 1A schema ----
        rename_map = {
            # ids & meta
            "player_key": "player_id",
            "Player": "player_name",
            "Position": "position",
            "Session ID": "session_id",
            "sessionid": "session_id",
            "type": "session_type",
            "session_category": "session_type",
            "Team": "team",
            "team_name": "team",
            "Opposition": "opponent",
            "opponent_team": "opponent",
            "Result": "match_result",

            # dates
            "Date": "date",
            "datetime": "date",
            "WeekStart": "week_start",   # optional, kept for reference

            # workload
            "Total_Distance": "distance_m",
            "Total Distance (m)": "distance_m",
            "total_distance_m": "distance_m",
            "distance": "distance_m",

            "HSD (m)": "high_speed_distance_m",
            "High Speed Distance (m)": "high_speed_distance_m",

            "Sprints": "sprints",
            "Accelerations": "accelerations",
            "Accels": "accelerations",
            "Decelerations": "decelerations",
            "Decels": "decelerations",

            "MaxSpeed": "max_speed_kmh",
            "Max Speed (km/h)": "max_speed_kmh",
            "max_speed": "max_speed_kmh",
            "PB_MaxSpeed": "pb_max_speed_kmh",

            "Acute": "acute_load",
            "Chronic": "chronic_load",
            "ACWR": "ratio_acwr",
            "RPE": "rpe",

            # wellness / HR
            "Sleep": "wellness_sleep",
            "Soreness": "wellness_soreness",
            "Availability": "availability_status",
            "HR Avg": "heart_rate_avg",
            "HR Max": "heart_rate_max",

            # minutes
            "Mins": "minutes",
            "Minutes": "minutes",
        }

        existing = {k: v for k, v in rename_map.items() if k in df.columns and v not in df.columns}
        if existing:
            df = df.rename(columns=existing)

        # parse flexible date
        if DATE_COL in df.columns:
            try:
                df[DATE_COL] = pd.to_datetime(df[DATE_COL], errors="coerce")
            except Exception:
                df[DATE_COL] = df[DATE_COL].apply(lambda x: parser.parse(str(x)) if pd.notna(x) else pd.NaT)
        return df
    except Exception as e:
        st.sidebar.error(f"Failed to read cache: {e}")
        return None

def init_state():
    st.session_state.setdefault("filters", {})
    st.session_state.setdefault("notes_path", "coach_notes.json")
    st.session_state.setdefault("notes", _load_notes(st.session_state["notes_path"]))

def get_data(path: str):
    return _read_cache(path)

def save_note(key: str, text: str):
    path = st.session_state.get("notes_path", "coach_notes.json")
    data = st.session_state.get("notes", {})
    if text.strip():
        data[key] = text.strip()
    else:
        data.pop(key, None)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        st.session_state["notes"] = data
        st.toast("Saved ✅")
    except Exception as e:
        st.error(f"Could not save note: {e}")
