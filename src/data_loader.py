# src/data_loader.py
from pathlib import Path
import pandas as pd
import streamlit as st

# Project root (one level up from src/)
ROOT = Path(__file__).resolve().parent.parent

TEAM_XLSX = ROOT / "Team_Report_ALL.xlsx"
CACHE_GZ = ROOT / "daily_cache.csv.gz"


@st.cache_data(show_spinner="Loading GPS data…")
def load_master() -> pd.DataFrame | None:
    """
    Load unified GPS dataset from either:
      • Team_Report_ALL.xlsx  (preferred)
      • daily_cache.csv.gz    (fallback)

    Returns a DataFrame with normalized column names:
      Player, Date, Session, SessionType, TotalDistance, HSRDistance,
      Sprints, Accelerations, Decelerations, MaxSpeed, Injury (optional)
    """
    if TEAM_XLSX.exists():
        df = pd.read_excel(TEAM_XLSX)
    elif CACHE_GZ.exists():
        df = pd.read_csv(CACHE_GZ, compression="gzip")
    else:
        return None

    # Normalize common columns
    col_map = {
        "Player Name": "Player",
        "Athlete": "Player",
        "Date (Local)": "Date",
        "Session Date": "Date",
        "Session Name": "Session",
        "Session Type": "SessionType",
        "Total Distance (m)": "TotalDistance",
        "Total Distance": "TotalDistance",
        "HSR Distance (m)": "HSRDistance",
        "HSR Distance": "HSRDistance",
        "Sprints Count": "Sprints",
        "Sprints": "Sprints",
        "Accelerations Count": "Accelerations",
        "Decelerations Count": "Decelerations",
        "Max Speed (m/s)": "MaxSpeed",
        "Max Speed": "MaxSpeed",
        "Injury Flag": "Injury",
        "Injury?": "Injury",
    }

    df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})

    # Parse dates
    if "Date" in df.columns:
        df["Date"] = pd.to_datetime(df["Date"], errors="coerce")

    # Force numeric on key metrics
    for col in [
        "TotalDistance",
        "HSRDistance",
        "Sprints",
        "Accelerations",
        "Decelerations",
        "MaxSpeed",
    ]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df
