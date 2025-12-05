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


# ---------- Helper to compute % delta safely ----------
def pct_delta(curr: float | None, prev: float | None) -> str:
    if curr is None or prev is None or prev == 0:
        return ""
    return f"{(curr - prev) / prev * 100:+.1f}% vs prev 7 days"


# ---------- Player flags (for 'Players to Watch') ----------
def compute_player_flags(this_week: pd.DataFrame, prev_week: pd.DataFrame) -> pd.DataFrame:
    if this_week is None or this_week.empty:
        return pd.DataFrame()

    # Determine player ID column
    if "player_key" in this_week.columns:
        player_id_col = "player_key"
    elif "Player" in this_week.columns:
        player_id_col = "Player"
    else:
        return pd.DataFrame()

    # Combined frame for name mapping
    combined = pd.concat([this_week, prev_week], ignore_index=True)

    if "Player" in combined.columns:
        name_map = (
            combined.dropna(subset=[player_id_col, "Player"])
            .drop_duplicates(subset=[player_id_col])
            .set_index(player_id_col)["Player"]
            .to_dict()
        )
    else:
        name_map = {}

    # Weekly distance this and prev (keep in raw units; here that's km)
    dist_this = (
        this_week.groupby(player_id_col)["Total_Distance"].sum()
        if "Total_Distance" in this_week.columns else pd.Series(dtype=float)
    )
    dist_prev = (
        prev_week.groupby(player_id_col)["Total_Distance"].sum()
        if ("Total_Distance" in prev_week.columns and not prev_week.empty)
        else pd.Series(dtype=float)
    )

    # Days active this and prev
    if "date" in this_week.columns:
        days_active_this = this_week.groupby(player_id_col)["date"].nunique()
    else:
        days_active_this = pd.Series(dtype=int)

    if "date" in prev_week.columns and not prev_week.empty:
        days_active_prev = prev_week.groupby(player_id_col)["date"].nunique()
    else:
        days_active_prev = pd.Series(dtype=int)

    # Below90PB days this week
    if "Below90PB" in this_week.columns and "date" in this_week.columns:
        below_df = this_week[this_week["Below90PB"] == True]
        below_days = (
            below_df.groupby(player_id_col)["date"].nunique()
            if not below_df.empty else pd.Series(dtype=int)
        )
    else:
        below_days = pd.Series(dtype=int)

    # Team averages (for high-load / low-attendance rules)
    team_avg_distance = dist_this.mean() if not dist_this.empty else None
    team_avg_days_active = days_active_this.mean() if not days_active_this.empty else None

    all_ids = sorted(
        set(dist_this.index).union(dist_prev.index)
        .union(days_active_this.index)
        .union(below_days.index)
    )

    records = []
    for pid in all_ids:
        weekly_dist = float(dist_this.get(pid, 0.0)) if not dist_this.empty else 0.0
        prev_weekly_dist = float(dist_prev.get(pid, 0.0)) if not dist_prev.empty else 0.0
        days_this = int(days_active_this.get(pid, 0)) if not days_active_this.empty else 0
        days_prev = int(days_active_prev.get(pid, 0)) if not days_active_prev.empty else 0
        below_count = int(below_days.get(pid, 0)) if not below_days.empty else 0

        reasons = []

        # Flag A1 – Repeated low PB days
        if below_count >= 3:
            reasons.append("Low PB exposure (≥3 days <90% PB)")

        # Flag B1 – High weekly distance vs team average
        if team_avg_distance is not None and team_avg_distance > 0 and weekly_dist >= 1.2 * team_avg_distance:
            reasons.append("High weekly distance (≥120% team avg)")

        # Flag C1 – Weekly distance spike vs previous week
        if prev_weekly_dist > 0 and weekly_dist >= 1.3 * prev_weekly_dist:
            reasons.append("Distance spike vs last week (≥30%)")

        # Flag D2 – Very low attendance
        if team_avg_days_active is not None and team_avg_days_active >= 3 and days_this <= 1:
            reasons.append("Very low attendance (≤1 day, team avg ≥3)")

        records.append({
            player_id_col: pid,
            "Player": name_map.get(pid, str(pid)),
            "weekly_distance": weekly_dist,          # km
            "prev_weekly_distance": prev_weekly_dist,  # km
            "days_active_this_week": days_this,
            "days_active_prev_week": days_prev,
            "below90pb_days": below_count,
            "flags": reasons,
        })

    flags_df = pd.DataFrame(records)
    flags_df["num_flags"] = flags_df["flags"].apply(len)
    return flags_df


def save_player_flags(flags_df: pd.DataFrame, root: Path) -> None:
    """
    Save per-player flags to reports/player_flags.csv so other pages (e.g. Players)
    can reuse them.
    """
    if flags_df is None or flags_df.empty:
        return
    reports_dir = root / "reports"
    reports_dir.mkdir(exist_ok=True)
    out_path = reports_dir / "player_flags.csv"
    try:
        flags_df.to_csv(out_path, index=False)
    except Exception as e:
        st.error(f"Error saving player_flags.csv: {e}")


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
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Distance (last 7 days)", "—")
    with col2:
        st.metric("High-Intensity Distance (last 7 days)", "—")
    with col3:
        st.metric("Avg %PB (last 7 days)", "—")
    with col4:
        st.metric("Players to Watch", "—")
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


# ---------- Compute KPIs ----------

# Total distance (km) this week & last week
if "Total_Distance" in this_week.columns:
    # Total_Distance is already in km
    td_this = this_week["Total_Distance"].sum()
    td_prev = (
        prev_week["Total_Distance"].sum()
        if "Total_Distance" in prev_week.columns and not prev_week.empty else None
    )
    td_label = f"{td_this:,.1f} km"
    td_delta = pct_delta(td_this, td_prev)
else:
    td_this = td_prev = None
    td_label = "—"
    td_delta = ""

# High-intensity distance (km) this week & last week
if "HID" in this_week.columns:
    # HID is in meters → convert to km for display
    hid_this_m = this_week["HID"].sum()
    hid_prev_m = (
        prev_week["HID"].sum()
        if "HID" in prev_week.columns and not prev_week.empty else None
    )
    hid_this = hid_this_m / 1000.0
    hid_prev = hid_prev_m / 1000.0 if hid_prev_m is not None else None

    hid_label = f"{hid_this:,.1f} km"
    hid_delta = pct_delta(hid_this, hid_prev)
else:
    hid_this = hid_prev = None
    hid_label = "—"
    hid_delta = ""

# Sprints this week & last week (for highlights, not KPI row)
s_label = "—"
s_delta = ""
if "No of Sprints" in this_week.columns:
    s_this = this_week["No of Sprints"].sum()
    s_prev = (
        prev_week["No of Sprints"].sum()
        if "No of Sprints" in prev_week.columns and not prev_week.empty else None
    )
    s_label = f"{int(s_this):,}"
    s_delta = pct_delta(s_this, s_prev)

# Avg %PB this week
if "%PB" in this_week.columns and not this_week["%PB"].dropna().empty:
    pb_this = this_week["%PB"].mean()
    pb_prev = (
        prev_week["%PB"].mean()
        if "%PB" in prev_week.columns and not prev_week["%PB"].dropna().empty
        else None
    )
    pb_label = f"{pb_this:.1f}%"
    pb_delta = pct_delta(pb_this, pb_prev)
else:
    pb_this = pb_prev = None
    pb_label = "—"
    pb_delta = ""

# Unique players active this week (used in highlights)
if "player_key" in this_week.columns:
    active_players = this_week["player_key"].nunique()
elif "Player" in this_week.columns:
    active_players = this_week["Player"].nunique()
else:
    active_players = None
players_label = f"{active_players}" if active_players is not None else "—"


# ---------- Player flags & 'Players to Watch' KPI ----------
flags_df = compute_player_flags(this_week, prev_week)
root = Path(__file__).parent
save_player_flags(flags_df, root)

# Also stash in session_state for easy reuse by other pages (Players page)
st.session_state["player_flags"] = flags_df

if not flags_df.empty:
    num_players_to_watch = int((flags_df["num_flags"] > 0).sum())
else:
    num_players_to_watch = 0

players_to_watch_label = f"{num_players_to_watch}" if num_players_to_watch > 0 else "0"


# ---------- KPI row ----------
k1, k2, k3, k4 = st.columns(4)
with k1:
    st.metric("Total Distance (last 7 days)", td_label, td_delta)
with k2:
    st.metric("High-Intensity Distance (last 7 days)", hid_label, hid_delta)
with k3:
    st.metric("Avg %PB (last 7 days)", pb_label, pb_delta)
with k4:
    st.metric("Players to Watch", players_to_watch_label)

st.caption(
    f"KPIs based on latest week with data: {week_start.date()} to {latest_date.date()}."
)

st.markdown("---")


# ---------- Season Weekly Distance ----------
st.subheader("Season Weekly Distance")

if "WeekStart" in daily.columns and not daily["WeekStart"].isna().all():
    weekly = (
        daily.dropna(subset=["WeekStart"])
        .groupby("WeekStart", as_index=False)["Total_Distance"]
        .sum()
        .sort_values("WeekStart")
    )

    if not weekly.empty:
        # Total_Distance already in km
        weekly = weekly.rename(columns={"Total_Distance": "Total_Distance_km"})
        weekly = weekly.set_index("WeekStart")
        st.line_chart(weekly["Total_Distance_km"], height=320)

        with st.expander("Show weekly distance table"):
            st.dataframe(
                weekly.reset_index(),
                use_container_width=True,
                hide_index=True,
            )
    else:
        st.info("No weekly distance data available yet.")
else:
    st.info("`WeekStart` column not found in daily cache; cannot show weekly trend.")

st.markdown("---")


# ---------- Highlights & Players to Watch ----------
left_col, right_col = st.columns([1.5, 1])

with left_col:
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
            hard_km = hardest_row["Total_Distance"]   # already km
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
            top_km = top_row["Total_Distance"]  # already km
            highlights.append(f"**Top distance player this week:** {top_name} — {top_km:,.1f} km.")

    # Sprints summary
    if s_label != "—":
        highlights.append(f"**Total sprints this week:** {s_label} ({s_delta or 'vs prev 7 days'}).")

    # Active players summary
    if active_players is not None:
        highlights.append(f"**Active players this week:** {active_players}.")

    # Players with ≥3 days Below90PB this week (already part of flags, but nice headline)
    if "Below90PB" in this_week.columns and "date" in this_week.columns:
        below_df = this_week[this_week["Below90PB"] == True]
        if not below_df.empty and ("player_key" in below_df.columns or "Player" in below_df.columns):
            id_col = "player_key" if "player_key" in below_df.columns else "Player"
            low_pb_days = below_df.groupby(id_col)["date"].nunique()
            n_red = int((low_pb_days >= 3).sum())
            if n_red > 0:
                highlights.append(f"**Players with ≥3 days below 90% PB this week:** {n_red}.")
            else:
                highlights.append("No players had ≥3 days below 90% PB this week.")
        else:
            below_days = int(below_df.shape[0])
            highlights.append(f"**Player-days <90% PB (this week):** {below_days}.")

    if not highlights:
        highlights.append("No highlight metrics available yet. Once more data is ingested, this section will populate.")

    st.markdown("\n\n".join(f"- {h}" for h in highlights))


with right_col:
    st.subheader("Players to Watch")

    if flags_df is None or flags_df.empty or (flags_df["num_flags"] == 0).all():
        st.caption("No players currently flagged based on workload rules.")
    else:
        # Only show players that actually have at least one flag
        watch_df = flags_df[flags_df["num_flags"] > 0].copy()

        # Compact display fields (weekly_distance is already km)
        watch_df["Dist (km)"] = watch_df["weekly_distance"].round(1)
        watch_df["Δ vs prev (%)"] = watch_df.apply(
            lambda r: ((r["weekly_distance"] - r["prev_weekly_distance"]) / r["prev_weekly_distance"] * 100)
            if r["prev_weekly_distance"] > 0 else None,
            axis=1,
        )
        watch_df["Low PB exposure days"] = watch_df["below90pb_days"]
        watch_df["Days active (this week)"] = watch_df["days_active_this_week"]
        watch_df["Flags"] = watch_df["flags"].apply(lambda lst: " | ".join(lst))

        # Compact summary table shown by default
        summary_cols = ["Player", "Flags", "Dist (km)", "Δ vs prev (%)"]
        existing_summary = [c for c in summary_cols if c in watch_df.columns]

        st.dataframe(
            watch_df[existing_summary],
            use_container_width=True,
            hide_index=True,
            height=260,
        )

        # Full detail in an expander (optional)
        with st.expander("Show full workload details"):
            detail_cols = [
                "Player",
                "Dist (km)",
                "Δ vs prev (%)",
                "Low PB exposure days",
                "Days active (this week)",
                "Flags",
            ]
            existing_detail = [c for c in detail_cols if c in watch_df.columns]

            st.dataframe(
                watch_df[existing_detail],
                use_container_width=True,
                hide_index=True,
            )

st.markdown("---")

# Optional notes section (for you / coach)
st.subheader("Coach Notes")
st.caption("Use this area to record context about this block (e.g., taper week, congested fixtures, etc.).")
_ = st.text_area("Notes (local only — not saved to file yet):", height=100)
