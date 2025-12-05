import streamlit as st
import pandas as pd
from pathlib import Path

from src.brand import inject_brand, inject_css, sidebar_header, enforce_calendar_white_text

st.set_page_config(
    page_title="Sessions — Fútbol Dashboard",
    page_icon="📅",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Tighten top padding a bit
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

# ---------- Branding ----------
inject_brand()
inject_css()
sidebar_header()


# ---------- Helpers ----------
def project_root() -> Path:
    # pages/ is one level under project root
    return Path(__file__).resolve().parent.parent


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
    using player_key/name matching (same idea as Players/Overview pages).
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
        empty_mask = merged["Position"].astype(str).str.strip().eq("")
        missing_mask = merged["Position"].isna() | empty_mask
        merged.loc[missing_mask, "Position"] = merged.loc[missing_mask, "Position_from_roster"]
    else:
        merged["Position"] = merged["Position_from_roster"]

    merged.drop(columns=["Position_from_roster"], errors="ignore", inplace=True)
    return merged


# ---------- Data loader ----------
def load_daily_cache() -> pd.DataFrame | None:
    """
    Load the Phase 0 daily cache produced by futbolData.py:
        ROOT/reports/daily_cache.csv.gz

    Expected columns (minimum):
      player_key, Player, Position, date, WeekStart,
      HID, Total_Distance, No of Sprints, Accelerations, Decelerations,
      MaxSpeed, PB_MaxSpeed, %PB, Below90PB,
      SessionCategory ('Game'/'Training'), IsGame (bool, optional)

    NOTE:
      Total_Distance is stored in KM.
      HID is stored in METERS (we'll convert to km only for display).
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

    # Normalize dtypes
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.normalize()

    if "WeekStart" in df.columns:
        df["WeekStart"] = pd.to_datetime(df["WeekStart"], errors="coerce").dt.normalize()

    numeric_cols = [
        "HID",
        "Total_Distance",
        "No of Sprints",
        "Accelerations",
        "Decelerations",
        "MaxSpeed",
        "PB_MaxSpeed",
        "%PB",
    ]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    if "Below90PB" in df.columns:
        df["Below90PB"] = df["Below90PB"].astype(str).str.lower().isin(["true", "1", "yes"])

    if "IsGame" in df.columns:
        df["IsGame"] = df["IsGame"].astype(str).str.lower().isin(["true", "1", "yes"])

    if "SessionCategory" in df.columns:
        df["SessionCategory"] = df["SessionCategory"].astype(str).str.strip()
    else:
        # Fallback: everything treated as Training if column missing
        df["SessionCategory"] = "Training"

    return df


# ---------- Page Title ----------
st.title("Sessions")
st.caption("Season overview of team sessions (daily rollups, training vs games).")


# ---------- Load Data ----------
daily = load_daily_cache()

if daily is None or daily.empty:
    st.warning(
        "No daily cache found.\n\n"
        "Run **futbolData.py** so it creates `reports/daily_cache.csv.gz`, "
        "then refresh this page."
    )
    enforce_calendar_white_text()
    st.stop()

if "date" not in daily.columns or daily["date"].isna().all():
    st.error("The daily cache is missing a valid `date` column. Check futbolData.py output.")
    enforce_calendar_white_text()
    st.stop()

# Attach Position from speedsPosition.xlsx
daily = attach_positions(daily)

daily_nonnull = daily.dropna(subset=["date"]).copy()
daily_nonnull["Day"] = daily_nonnull["date"].dt.normalize()


# ---------- Build day-level summary ----------
# Aggregate to one row per calendar day (session)
# NOTE: We no longer keep an IsGameDay column; we derive SessionCategory directly.
day_group = (
    daily_nonnull
    .groupby("Day", as_index=False)
    .agg(
        Team_Distance_km=("Total_Distance", "sum"),
        Avg_MaxSpeed=("MaxSpeed", "mean"),
        Players_Tracked=("player_key", "nunique"),
        SessionCategory=(
            "SessionCategory",
            lambda s: "Game" if (s == "Game").any() else "Training",
        ),
    )
)

day_group["Team_Distance_km"] = day_group["Team_Distance_km"].round(1)
day_group["Avg_MaxSpeed"] = day_group["Avg_MaxSpeed"].round(1)


def render_session_tab(tab_label: str, category_filter: str | None, key_prefix: str):
    """
    Render one of the tabs: All / Training / Games.
    category_filter: None (All), "Training", or "Game".
    """
    if category_filter is None:
        day_df = day_group.copy()
    else:
        day_df = day_group.loc[day_group["SessionCategory"] == category_filter].copy()

    if day_df.empty:
        st.info(f"No sessions found for **{tab_label}**.")
        return

    # Sort most recent first
    day_df = day_df.sort_values("Day", ascending=False).reset_index(drop=True)

    # Display table of sessions
    display = day_df.copy()
    display.insert(0, "#", range(1, len(display) + 1))
    display["Day"] = display["Day"].dt.strftime("%Y-%m-%d")
    display = display.rename(
        columns={
            "Day": "Date",
            "SessionCategory": "Type",
            "Team_Distance_km": "Total Distance (km)",
            "Avg_MaxSpeed": "Avg Max Speed (km/h)",
            "Players_Tracked": "Players Tracked",
        }
    )
    st.subheader(f"{tab_label} sessions")
    st.dataframe(display, use_container_width=True, height=320, hide_index=True)

    # Session selector (acts like "clicking" a row)
    session_labels = display["Date"].tolist()
    if not session_labels:
        st.info("No sessions available to inspect.")
        return

    default_idx = 0  # most recent by our sort
    selected_label = st.selectbox(
        f"Select a {tab_label.lower()} day to view player details",
        session_labels,
        index=default_idx,
        key=f"{key_prefix}_day_select",
    )
    selected_day = pd.to_datetime(selected_label).normalize()

    # Filter underlying player-day rows for that date
    detail_df = daily_nonnull.loc[daily_nonnull["Day"] == selected_day].copy()

    if category_filter is not None:
        detail_df = detail_df.loc[detail_df["SessionCategory"] == category_filter].copy()

    if detail_df.empty:
        st.info("No player data recorded for this day.")
        return

    # Build per-player table (daily is already one row per player/day)
    session_players = detail_df.copy()

    # Derived columns for display
    if "Total_Distance" in session_players.columns:
        session_players["Total Distance (km)"] = session_players["Total_Distance"].round(1)

    if "HID" in session_players.columns:
        session_players["HID (km)"] = (session_players["HID"] / 1000.0).round(1)

    # Clean %PB
    if "%PB" in session_players.columns:
        session_players["%PB"] = session_players["%PB"].round(1)

    # Build final column order
    cols = []
    if "Player" in session_players.columns:
        cols.append("Player")
    if "Position" in session_players.columns:
        cols.append("Position")
    if "SessionCategory" in session_players.columns:
        cols.append("SessionCategory")
    for c in [
        "Total Distance (km)",
        "HID (km)",
        "No of Sprints",
        "Accelerations",
        "Decelerations",
        "MaxSpeed",
        "%PB",
    ]:
        if c in session_players.columns:
            cols.append(c)

    player_table = session_players[cols].copy()

    # Rename headers nicer
    rename_map = {
        "SessionCategory": "Type",
        "No of Sprints": "Sprints",
        "MaxSpeed": "Max Speed (km/h)",
        "%PB": "% of PB",
    }
    player_table = player_table.rename(columns=rename_map)

    # Sort by total distance if present
    sort_col = "Total Distance (km)" if "Total Distance (km)" in player_table.columns else None
    if sort_col:
        player_table = player_table.sort_values(sort_col, ascending=False)

    player_table = player_table.reset_index(drop=True)
    player_table.insert(0, "#", range(1, len(player_table) + 1))

    st.markdown(f"### Session details — {selected_label}")
    st.dataframe(player_table, use_container_width=True, height=400, hide_index=True)


# ---------- Tabs for All / Training / Games ----------
tab_all, tab_train, tab_games = st.tabs(["All", "Training", "Games"])

with tab_all:
    render_session_tab("All", category_filter=None, key_prefix="all")

with tab_train:
    render_session_tab("Training", category_filter="Training", key_prefix="training")

with tab_games:
    render_session_tab("Games", category_filter="Game", key_prefix="games")

st.markdown("---")

# ---------- Team load over time ----------
st.subheader("Team Load Over Time (All Sessions)")

team_trend = (
    day_group[["Day", "Team_Distance_km"]]
    .sort_values("Day")
    .set_index("Day")
)

if not team_trend.empty:
    st.line_chart(team_trend["Team_Distance_km"], height=320)
else:
    st.info("No team distance data available to plot.")

st.markdown("---")

# ---------- Top 5 hardest sessions ----------
st.subheader("Top 5 Hardest Sessions (by team distance)")

if not day_group.empty:
    hardest = (
        day_group.sort_values("Team_Distance_km", ascending=False)
        .head(5)
        .copy()
    )
    hardest["Label"] = (
        hardest["Day"].dt.strftime("%m-%d")
        + " — "
        + hardest["SessionCategory"]
    )
    hardest = hardest.set_index("Label")

    st.bar_chart(hardest["Team_Distance_km"], height=280)
else:
    st.info("No sessions available to rank.")

enforce_calendar_white_text()
