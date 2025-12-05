import streamlit as st
import pandas as pd
from pathlib import Path

from src.brand import inject_brand, inject_css, sidebar_header

st.set_page_config(
    page_title="Overview — Fútbol Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Tighten top padding so the page doesn't start too low
st.markdown(
    """
    <style>
    .block-container {
        padding-top: .5rem !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------- Branding / Layout ----------
inject_brand()
inject_css()
sidebar_header()


# ---------- Helpers ----------
def project_root() -> Path:
    # pages/ is one level under project root
    return Path(__file__).resolve().parent.parent


# ---------- Load daily cache ----------
def load_daily_cache() -> pd.DataFrame | None:
    """
    Load the Phase 0 daily cache produced by futbolData.py:
        ROOT/reports/daily_cache.csv.gz

    Expected columns (minimum):
      player_key, Player, date, WeekStart,
      HID, Total_Distance, No of Sprints, Accelerations, Decelerations,
      MaxSpeed, PB_MaxSpeed, %PB, Below90PB
    """
    root = project_root()
    cache_path = root / "reports" / "daily_cache.csv.gz"

    if not cache_path.exists():
        return None

    try:
        df = pd.read_csv(cache_path)
    except Exception as e:
        st.error(f"Error reading {cache_path.name}: {e}")
        return None

    # Normalize dates
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.normalize()
    if "WeekStart" in df.columns:
        df["WeekStart"] = pd.to_datetime(df["WeekStart"], errors="coerce").dt.normalize()

    # Numeric fields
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

    # Booleans
    if "Below90PB" in df.columns and df["Below90PB"].dtype != bool:
        df["Below90PB"] = df["Below90PB"].astype(str).str.lower().isin(["true", "1", "yes"])

    return df


# ---------- Load positions from speedsPosition.xlsx ----------
def load_roster_positions() -> pd.DataFrame | None:
    """
    Load Player + Position from:
        ROOT/positions/speedsPosition.xlsx

    Expected columns (case-insensitive):
      Name, Position/POS
    """
    root = project_root()
    roster_path = root / "positions" / "speedsPosition.xlsx"

    if not roster_path.exists():
        return None

    try:
        speeds = pd.read_excel(roster_path)
    except Exception as e:
        st.error(f"Error reading speedsPosition.xlsx: {e}")
        return None

    cols = {c.lower(): c for c in speeds.columns}

    def col(candidates: list[str]):
        for k in candidates:
            if k in cols:
                return cols[k]
        return None

    name_col = col(["name", "player"])
    pos_col = col(["position", "pos"])

    if not name_col:
        st.error("speedsPosition.xlsx is missing a Name column.")
        return None

    roster = pd.DataFrame()
    roster["Player"] = speeds[name_col].astype(str).str.strip()
    roster["Position"] = speeds[pos_col].astype(str).str.strip() if pos_col else ""

    # canonical key for joining
    roster["player_key"] = roster["Player"].str.casefold()

    roster = (
        roster.dropna(subset=["player_key"])
        .drop_duplicates(subset=["player_key"])
        .reset_index(drop=True)
    )
    return roster[["player_key", "Player", "Position"]]


def attach_positions(daily: pd.DataFrame) -> pd.DataFrame:
    """
    Ensure daily has a Position column by merging from speedsPosition.xlsx,
    using player_key/name matching (same idea as Players page).
    """
    if daily is None or daily.empty:
        return daily

    roster = load_roster_positions()
    if roster is None or roster.empty:
        # No roster file, return as-is
        return daily

    df = daily.copy()

    # Make sure we have a key to join on
    if "player_key" not in df.columns:
        if "Player" in df.columns:
            df["player_key"] = df["Player"].astype(str).str.casefold()
        else:
            return df  # can't join

    merged = df.merge(
        roster[["player_key", "Position"]],
        on="player_key",
        how="left",
        suffixes=("", "_from_roster"),
    )

    # If daily already had Position, fill gaps with roster Position
    if "Position" in merged.columns:
        # Some old caches might have blank strings; treat as missing
        empty_mask = merged["Position"].astype(str).str.strip().eq("")
        missing_mask = merged["Position"].isna() | empty_mask
        merged.loc[missing_mask, "Position"] = merged.loc[missing_mask, "Position_from_roster"]
    else:
        merged["Position"] = merged["Position_from_roster"]

    merged.drop(columns=["Position_from_roster"], errors="ignore", inplace=True)
    return merged


# ---------- Page Title ----------
st.title("Overview")
st.caption("Team workload overview using daily GPS rollups (Phase 0 cache).")


# ---------- Load & prep data ----------
daily = load_daily_cache()

if daily is None or daily.empty:
    st.warning(
        "No daily cache found.\n\n"
        "Run **futbolData.py** so it creates `reports/daily_cache.csv.gz`, "
        "then refresh this page."
    )
    st.stop()

if "date" not in daily.columns or daily["date"].isna().all():
    st.error("The daily cache is missing a valid `date` column. Check futbolData.py output.")
    st.stop()

# Bring in Position from speedsPosition.xlsx (same source as Players page)
daily = attach_positions(daily)

daily_nonnull = daily.dropna(subset=["date"])


# ---------- Global Filters (main area, not sidebar) ----------
st.subheader("Filters")

col_time, col_pos = st.columns(2)

selected_week = None
timeframe_label = "Full season"

# Timeframe: Full season vs individual week (based on WeekStart)
with col_time:
    if "WeekStart" in daily_nonnull.columns and daily_nonnull["WeekStart"].notna().any():
        weeks = (
            daily_nonnull["WeekStart"]
            .dropna()
            .drop_duplicates()
            .sort_values()
            .tolist()
        )

        week_labels = ["Full season"] + [f"Week of {pd.to_datetime(w).date()}" for w in weeks]

        timeframe_label = st.selectbox(
            "Timeframe",
            week_labels,
            index=0,
        )

        if timeframe_label != "Full season":
            # Map label back to the corresponding week value
            idx = week_labels.index(timeframe_label) - 1
            selected_week = pd.to_datetime(weeks[idx])
    else:
        st.markdown("**Timeframe:** Full season (no WeekStart values found in cache)")

# Position filter (global)
with col_pos:
    if "Position" in daily_nonnull.columns:
        positions = ["All"] + sorted(
            [
                p
                for p in daily_nonnull["Position"].dropna().unique().tolist()
                if str(p).strip() != ""
            ]
        )
    else:
        positions = ["All"]

    position_filter = st.selectbox("Position", positions, index=0)

# Apply filters
filtered = daily_nonnull.copy()

# Week / timeframe filter
if selected_week is not None and "WeekStart" in filtered.columns:
    filtered = filtered[filtered["WeekStart"] == selected_week]

# Position filter
if position_filter != "All" and "Position" in filtered.columns:
    filtered = filtered[filtered["Position"] == position_filter]

if filtered.empty:
    st.info("No data for the selected filters.")
    st.stop()


# ---------- KPIs ----------
if "player_key" in filtered.columns:
    active_players = filtered["player_key"].nunique()
elif "Player" in filtered.columns:
    active_players = filtered["Player"].nunique()
else:
    active_players = None

players_label = f"{active_players}" if active_players is not None else "—"

if "Total_Distance" in filtered.columns:
    total_km = filtered["Total_Distance"].sum()
    total_km_label = f"{total_km:,.1f} km"
else:
    total_km = None
    total_km_label = "—"

if "%PB" in filtered.columns and not filtered["%PB"].dropna().empty:
    avg_pb = filtered["%PB"].mean()
    avg_pb_label = f"{avg_pb:.1f}%"
else:
    avg_pb_label = "—"

if "Below90PB" in filtered.columns:
    below_days = int(filtered["Below90PB"].sum())
    below_days_label = f"{below_days}"
else:
    below_days_label = "—"

k1, k2, k3, k4 = st.columns(4)
with k1:
    st.metric("Active Players", players_label)
with k2:
    st.metric("Total Distance (km)", total_km_label)
with k3:
    st.metric("Avg %PB", avg_pb_label)
with k4:
    st.metric("Player-days < 90% PB", below_days_label)

# Caption based on timeframe
if selected_week is None:
    tf_caption = "Full season"
else:
    tf_caption = f"Week of {selected_week.date()}"

st.caption(
    f"KPIs based on **{tf_caption}** "
    f"({filtered['date'].dt.date.nunique()} days)."
)

st.markdown("---")


# ---------- Weekly Workload Trend ----------
st.subheader("Weekly Workload Trend")

if "WeekStart" in filtered.columns and not filtered["WeekStart"].isna().all():
    metric_options = {"Total distance (km)": "Total_Distance"}
    if "HID" in filtered.columns:
        metric_options["High-intensity distance (km)"] = "HID"

    metric_label = st.radio(
        "Metric",
        list(metric_options.keys()),
        horizontal=True,
        key="weekly_metric",
    )
    metric_col = metric_options[metric_label]

    if metric_col in filtered.columns:
        weekly = (
            filtered.dropna(subset=["WeekStart"])
            .groupby("WeekStart", as_index=False)[metric_col]
            .sum()
            .sort_values("WeekStart")
        )
        if not weekly.empty:
            if metric_col == "HID":
                weekly["value_km"] = (weekly[metric_col] / 1000.0).round(1)
            else:
                weekly["value_km"] = weekly[metric_col]

            weekly = weekly.set_index("WeekStart")
            st.line_chart(weekly["value_km"], height=320)
        else:
            st.info("No weekly data available for this filter range.")
    else:
        st.info(f"`{metric_col}` column not available in daily cache.")
else:
    st.info("`WeekStart` column not found in daily cache; cannot show weekly trend.")

st.markdown("---")


# ---------- Distance by Position ----------
st.subheader("Distance by Position")

if "Position" in filtered.columns:
    metric_options_pos = {"Total distance (km)": "Total_Distance"}
    if "HID" in filtered.columns:
        metric_options_pos["High-intensity distance (km)"] = "HID"

    metric_label_pos = st.radio(
        "Metric",
        list(metric_options_pos.keys()),
        horizontal=True,
        key="pos_metric",
    )
    metric_col_pos = metric_options_pos[metric_label_pos]

    if metric_col_pos in filtered.columns:
        by_pos = (
            filtered.groupby("Position", as_index=False)[metric_col_pos]
            .sum()
            .sort_values(metric_col_pos, ascending=False)
        )
        if not by_pos.empty:
            if metric_col_pos == "HID":
                by_pos["value_km"] = (by_pos[metric_col_pos] / 1000.0).round(1)
            else:
                by_pos["value_km"] = by_pos[metric_col_pos]

            by_pos = by_pos.set_index("Position")
            st.bar_chart(by_pos["value_km"], height=300)
        else:
            st.info("No distance data by position for this filter range.")
    else:
        st.info(f"`{metric_col_pos}` column not available in daily cache.")
else:
    st.info("`Position` column not available for position breakdown.")

st.markdown("---")


# ---------- Player Summary Table ----------
st.subheader("Player Summary (filtered range)")

group_cols = []
if "player_key" in filtered.columns:
    group_cols.append("player_key")
if "Player" in filtered.columns:
    group_cols.append("Player")
if "Position" in filtered.columns:
    group_cols.append("Position")

if group_cols:
    agg_dict: dict[str, tuple[str, str]] = {}

    if "Total_Distance" in filtered.columns:
        agg_dict["Total_Distance"] = ("Total_Distance", "sum")

    agg_dict["Days_Recorded"] = ("date", "nunique")

    if "%PB" in filtered.columns:
        agg_dict["Avg_PB"] = ("%PB", "mean")

    if "Below90PB" in filtered.columns:
        agg_dict["Days_Below90PB"] = ("Below90PB", "sum")

    summary = filtered.groupby(group_cols).agg(**agg_dict).reset_index()

    # Distances already in km
    if "Total_Distance" in summary.columns:
        summary["Total Distance (km)"] = summary["Total_Distance"].round(1)
        summary["Total Distance (mi)"] = (summary["Total Distance (km)"] * 0.621371).round(1)
        summary = summary.drop(columns=["Total_Distance"])

    if "Avg_PB" in summary.columns:
        summary["Avg %PB"] = summary["Avg_PB"].round(1)
        summary = summary.drop(columns=["Avg_PB"])

    if "Days_Below90PB" in summary.columns:
        summary["Days < 90% PB"] = summary["Days_Below90PB"].astype(int)
        summary = summary.drop(columns=["Days_Below90PB"])

    summary = summary.rename(
        columns={
            "Days_Recorded": "Days Recorded",
        }
    )

    # Drop internal key from display if we have Player column
    if "player_key" in summary.columns and "Player" in summary.columns:
        summary = summary.drop(columns=["player_key"])

    # Sort & add # column
    sort_col = "Total Distance (km)" if "Total Distance (km)" in summary.columns else None
    if sort_col:
        summary = summary.sort_values(sort_col, ascending=False)

    summary = summary.reset_index(drop=True)
    summary.insert(0, "#", range(1, len(summary) + 1))

    st.dataframe(summary, use_container_width=True, height=400, hide_index=True)
else:
    st.info("Not enough columns to build a player summary (need Player and/or player_key).")
