# app.py  — Home page (team-level summary from reports/daily_cache.csv.gz)

import streamlit as st
import pandas as pd
from pathlib import Path

from src.brand import inject_brand


# ---------- Page config & branding ----------
st.set_page_config(
    page_title="Home — Fútbol Dashboard",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Global branding (sidebar, colors, logo)
inject_brand(show_logo=True, logo_path="great_dane.png")


# ---------- Data loader (daily cache from reports/) ----------
def load_daily_cache() -> pd.DataFrame | None:
    """
    Load the Phase 0 daily cache produced by futbolData.py:
        reports/daily_cache.csv.gz

    Expected columns (at minimum):
      player_key, Player, Position, date, WeekStart,
      HID, Total_Distance, No of Sprints, Accelerations, Decelerations,
      MaxSpeed, PB_MaxSpeed, %PB, Below90PB
    """
    root = Path(__file__).parent
    cache_path = root / "reports" / "daily_cache.csv.gz"

    if not cache_path.exists():
        return None

    try:
        df = pd.read_csv(cache_path)
    except Exception as e:
        st.error(f"Error reading {cache_path.name}: {e}")
        return None

    # Normalize dtypes
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.normalize()

    if "WeekStart" in df.columns:
        df["WeekStart"] = pd.to_datetime(df["WeekStart"], errors="coerce").dt.normalize()

    # Coerce numeric metrics just in case
    for col in [
        "HID",
        "Total_Distance",
        "No of Sprints",
        "Accelerations",
        "Decelerations",
        "MaxSpeed",
        "PB_MaxSpeed",
        "%PB",
    ]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    if "Below90PB" in df.columns:
        # If it came in as 0/1 or text, convert to boolean
        if df["Below90PB"].dtype != bool:
            df["Below90PB"] = df["Below90PB"].astype(str).str.lower().isin(["true", "1", "yes"])

    return df


# ---------- Page title ----------
st.title("Home")
st.caption("UAlbany Men's Soccer — Weekly team workload snapshot powered by GPS.")


# ---------- Load data ----------
daily = load_daily_cache()

if daily is None or daily.empty:
    st.warning(
        "No daily cache found yet.\n\n"
        "Run **futbolData.py** so it creates `reports/daily_cache.csv.gz`, "
        "then refresh this page."
    )

    # Keep a minimal placeholder layout so the page doesn't feel broken
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Total Distance (last 7 days)", "—")
    with col2:
        st.metric("Sprints (last 7 days)", "—")
    with col3:
        st.metric("Avg %PB (last 7 days)", "—")
    st.stop()

# Make sure we have usable dates
if "date" not in daily.columns or daily["date"].isna().all():
    st.error("The daily cache is missing a valid `date` column. Check futbolData.py output.")
    st.stop()

daily_nonnull = daily.dropna(subset=["date"])

latest_date = daily_nonnull["date"].max().normalize()
week_start = latest_date - pd.Timedelta(days=6)   # last 7 days inclusive
prev_week_start = week_start - pd.Timedelta(days=7)
prev_week_end = week_start - pd.Timedelta(days=1)

this_week = daily_nonnull[
    (daily_nonnull["date"] >= week_start) & (daily_nonnull["date"] <= latest_date)
]
prev_week = daily_nonnull[
    (daily_nonnull["date"] >= prev_week_start) & (daily_nonnull["date"] <= prev_week_end)
]


# ---------- Helper to compute % delta safely ----------
def pct_delta(curr: float | None, prev: float | None) -> str:
    if curr is None or prev is None or prev == 0:
        return ""
    return f"{(curr - prev) / prev * 100:+.1f}% vs prev 7 days"


# ---------- KPI row ----------
# Total distance (km) this week & last week
if "Total_Distance" in this_week.columns:
    td_this = this_week["Total_Distance"].sum() / 1000
    td_prev = prev_week["Total_Distance"].sum() / 1000 if not prev_week.empty else None
    td_label = f"{td_this:,.1f} km"
    td_delta = pct_delta(td_this, td_prev)
else:
    td_this = td_prev = None
    td_label = "—"
    td_delta = ""

# Sprints this week & last week
s_label = "—"
s_delta = ""
if "No of Sprints" in this_week.columns:
    s_this = this_week["No of Sprints"].sum()
    s_prev = prev_week["No of Sprints"].sum() if "No of Sprints" in prev_week.columns else None
    s_label = f"{int(s_this):,}"
    s_delta = pct_delta(s_this, s_prev)

# Avg %PB this week
if "%PB" in this_week.columns and not this_week["%PB"].dropna().empty:
    pb_this = this_week["%PB"].mean()
    pb_prev = prev_week["%PB"].mean() if "%PB" in prev_week.columns and not prev_week["%PB"].dropna().empty else None
    pb_label = f"{pb_this:.1f}%"
    pb_delta = pct_delta(pb_this, pb_prev)
else:
    pb_label = "—"
    pb_delta = ""

# Player-days Below90PB this week
below_label = "—"
if "Below90PB" in this_week.columns:
    below_days = int(this_week["Below90PB"].sum())
    below_label = f"{below_days}"

# Unique players active this week
if "player_key" in this_week.columns:
    active_players = this_week["player_key"].nunique()
else:
    active_players = this_week["Player"].nunique() if "Player" in this_week.columns else None
players_label = f"{active_players}" if active_players is not None else "—"

# Display metrics
k1, k2, k3, k4 = st.columns(4)
with k1:
    st.metric("Total Distance (last 7 days)", td_label, td_delta)
with k2:
    st.metric("Sprints (last 7 days)", s_label, s_delta)
with k3:
    st.metric("Avg %PB (last 7 days)", pb_label, pb_delta)
with k4:
    st.metric("Active Players (last 7 days)", players_label)

st.markdown("---")


# ---------- Weekly workload trend ----------
st.subheader("Weekly Workload Trend")

if "WeekStart" in daily.columns and not daily["WeekStart"].isna().all():
    weekly = (
        daily.dropna(subset=["WeekStart"])
        .groupby("WeekStart", as_index=False)["Total_Distance"]
        .sum()
        .sort_values("WeekStart")
    )
    if not weekly.empty:
        weekly["Total_Distance_km"] = weekly["Total_Distance"] / 1000
        weekly = weekly.set_index("WeekStart")
        st.line_chart(weekly["Total_Distance_km"], height=320)
    else:
        st.info("No weekly distance data available yet.")
else:
    st.info("`WeekStart` column not found in daily cache; cannot show weekly trend.")

st.markdown("---")


# ---------- Highlights section ----------
st.subheader("Highlights (last 7 days)")

highlights = []

# Hardest day this week (by team total distance)
if "Total_Distance" in this_week.columns:
    by_day = (
        this_week.groupby("date", as_index=False)["Total_Distance"]
        .sum()
        .sort_values("Total_Distance", ascending=False)
    )
    if not by_day.empty:
        hardest_row = by_day.iloc[0]
        hard_date = hardest_row["date"].date()
        hard_km = hardest_row["Total_Distance"] / 1000
        highlights.append(f"**Hardest day:** {hard_date} — {hard_km:,.1f} km (team total).")

# Top distance player this week
if {"Player", "Total_Distance"}.issubset(this_week.columns):
    by_player = (
        this_week.groupby("Player", as_index=False)["Total_Distance"]
        .sum()
        .sort_values("Total_Distance", ascending=False)
    )
    if not by_player.empty:
        top_row = by_player.iloc[0]
        top_name = top_row["Player"]
        top_km = top_row["Total_Distance"] / 1000
        highlights.append(f"**Top distance player this week:** {top_name} — {top_km:,.1f} km.")

# Players with ≥3 days Below90PB this week
if {"player_key", "Below90PB", "date"}.issubset(this_week.columns):
    low_pb_days = (
        this_week[this_week["Below90PB"]]
        .groupby("player_key")["date"]
        .nunique()
    )
    if not low_pb_days.empty:
        n_red = int((low_pb_days >= 3).sum())
        if n_red > 0:
            highlights.append(f"**Players with ≥3 days below 90% PB this week:** {n_red}.")
        else:
            highlights.append("No players had ≥3 days below 90% PB this week.")
elif "Below90PB" in this_week.columns:
    # fallback without player_key
    below_days = int(this_week["Below90PB"].sum())
    highlights.append(f"**Player-days <90% PB (this week):** {below_days}.")

if not highlights:
    highlights.append("No highlight metrics available yet. Once more data is ingested, this section will populate.")

st.markdown("\n\n".join(f"- {h}" for h in highlights))

st.markdown("---")

# Optional notes section (for you / coach)
st.subheader("Coach Notes")
st.caption("Use this area to record context about this block (e.g., taper week, congested fixtures, etc.).")
_ = st.text_area("Notes (local only — not saved to file yet):", height=100)
