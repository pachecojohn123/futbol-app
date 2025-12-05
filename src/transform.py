from __future__ import annotations
import pandas as pd, numpy as np
from .constants import *

def ensure_columns(df: pd.DataFrame) -> pd.DataFrame:
    expected = [DATE_COL, PLAYER_ID, PLAYER_NAME, SESSION_ID, SESSION_TYPE, TEAM_COL,
                POSITION_COL, OPPONENT_COL, RESULT_COL] + CORE_NUM_COLS + WELLNESS_COLS
    for col in expected:
        if col not in df.columns:
            df[col] = np.nan
    return df

def apply_filters(df: pd.DataFrame, filters: dict) -> pd.DataFrame:
    if df is None or df.empty: return df
    x = df.copy()
    if filters.get("date_range"):
        start, end = filters["date_range"]
        if start: x = x[x[DATE_COL] >= pd.to_datetime(start)]
        if end:   x = x[x[DATE_COL] <= pd.to_datetime(end)]
    if filters.get("teams"):
        x = x[x[TEAM_COL].isin(filters["teams"])]
    if filters.get("session_types"):
        x = x[x[SESSION_TYPE].isin(filters["session_types"])]
    if filters.get("players"):
        key = PLAYER_NAME if PLAYER_NAME in x.columns else PLAYER_ID
        x = x[x[key].isin(filters["players"])]
    return x

def kpis_team(df: pd.DataFrame) -> dict:
    if df is None or df.empty:
        return {"players":0,"sessions":0,"minutes":0,"distance_km":0.0,"avg_max_speed":0.0,"acwr_high":0}
    players = df[PLAYER_ID].nunique(dropna=True) if PLAYER_ID in df else df[PLAYER_NAME].nunique(dropna=True)
    sessions = df[SESSION_ID].nunique(dropna=True) if SESSION_ID in df else 0
    minutes = float(df.get("minutes", pd.Series(dtype=float)).sum())
    distance_km = float(df.get("distance_m", pd.Series(dtype=float)).sum()/1000.0)
    avg_max_speed = float(df.get("max_speed_kmh", pd.Series(dtype=float)).mean())
    acwr_high = int((df.get("ratio_acwr", pd.Series(dtype=float)) > 1.5).sum())
    return {
        "players": players,
        "sessions": sessions,
        "minutes": round(minutes),
        "distance_km": round(distance_km, 2),
        "avg_max_speed": 0.0 if pd.isna(avg_max_speed) else round(avg_max_speed, 2),
        "acwr_high": acwr_high,
    }

def per_player_agg(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty: return pd.DataFrame()
    agg = df.groupby([PLAYER_ID, PLAYER_NAME], dropna=False).agg({
        "minutes":"sum","distance_m":"sum","sprints":"sum",
        "accelerations":"sum","decelerations":"sum","max_speed_kmh":"max",
    }).reset_index()
    agg["distance_km"] = agg["distance_m"]/1000.0
    return agg
