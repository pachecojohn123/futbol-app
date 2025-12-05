import re
import base64
from pathlib import Path

import pandas as pd
import streamlit as st

from src.brand import inject_brand, enforce_calendar_white_text, inject_css, sidebar_header

# ---------- Page config & branding ----------
st.set_page_config(
    page_title="Players — Fútbol Dashboard",
    page_icon="🧍‍♂️",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_brand()
inject_css()
sidebar_header()

# Tighten top padding so the page doesn't start too low
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.5rem !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- Page-specific styling (roster + FIFA card) ---
st.markdown(
    """
<style>
.ua-label {
  color: #ffffff;
  font-weight: 600;
  margin-bottom: 4px;
  letter-spacing: .2px;
}

/* Continuous purple header bar for roster */
.roster-header-row {
  display: grid;
  grid-template-columns: 0.5fr 0.8fr 3.5fr 0.7fr 0.7fr 0.7fr 0.7fr;
  background: #46166B;
  border-radius: 6px 6px 0 0;
  margin-bottom: 2px;
}
.roster-header-row .roster-header {
  font-weight: 700;
  font-size: 0.8rem;
  text-transform: uppercase;
  color: #ffffff;
  padding: 4px 8px;
}

/* Roster body rows */
.roster-row-text {
  font-size: 0.9rem;
  padding: 4px 8px;
  border-bottom: 1px solid rgba(0,0,0,0.05);
}

/* Little thumb next to each player in the roster */
.roster-thumb {
  border-radius: 8px;
  border: 2px solid rgba(255,255,255,0.6);
  box-shadow: 0 2px 6px rgba(0,0,0,0.35);
}

/* FIFA-style card on the right */
.fifa-card {
  background: linear-gradient(135deg, #46166B, #2b0d40);
  color: #ffffff;
  border-radius: 16px;
  padding: 14px 18px;
  margin-bottom: 16px;
  box-shadow: 0 10px 18px rgba(0,0,0,0.15);
}

/* Big headshot with gold border + glow */
.fifa-headshot {
  border-radius: 14px;
  border: 3px solid #f2a900;
  box-shadow: 0 6px 14px rgba(0,0,0,0.55);
}

.fifa-name {
  font-size: 1.2rem;
  font-weight: 700;
  margin-bottom: 4px;
}
.fifa-meta-row {
  font-size: 0.9rem;
  margin-bottom: 2px;
}
.fifa-label {
  font-weight: 600;
  color: #f2a900;
}
</style>
""",
    unsafe_allow_html=True,
)

st.title("Players")
st.caption("Browse the roster and drill into detailed GPS stats for each player.")


# ---------- Data loader (same logic as Overview page) ----------
def load_daily_cache() -> pd.DataFrame | None:
    """
    Load the Phase 0 daily cache produced by futbolData.py:
        ROOT/reports/daily_cache.csv.gz

    Expected columns (minimum):
      player_key, Player, Position, date, WeekStart,
      HID, Total_Distance, No of Sprints, Accelerations, Decelerations,
      MaxSpeed, PB_MaxSpeed, %PB, Below90PB

    NOTE:
      Total_Distance is stored in KM.
      HID is stored in METERS (we'll convert to km only when needed).
      MaxSpeed / PB_MaxSpeed are in KM/H.
    """
    root = Path(__file__).resolve().parent.parent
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

    if "Below90PB" in df.columns and df["Below90PB"].dtype != bool:
        df["Below90PB"] = df["Below90PB"].astype(str).str.lower().isin(["true", "1", "yes"])

    return df


# ---------- Roster loader (from speedsPosition.xlsx) ----------
def load_roster_from_speeds() -> pd.DataFrame | None:
    """
    Load roster info (number, position, height, weight, year, PB speed) from:
        PROJECT_ROOT/positions/speedsPosition.xlsx

    Expected columns (case-insensitive):
      Name, Position/POS, NO or NO., HT, WT, YR, TopSpeed
      where TopSpeed is PB max speed in km/h.
    """
    root = Path(__file__).resolve().parent.parent
    roster_path = root / "positions" / "speedsPosition.xlsx"

    if not roster_path.exists():
        return None

    try:
        speeds = pd.read_excel(roster_path)
    except Exception as e:
        st.error(f"Error reading speedsPosition.xlsx: {e}")
        return None

    cols = {c.lower(): c for c in speeds.columns}

    def col(keys: list[str]):
        for k in keys:
            if k in cols:
                return cols[k]
        return None

    name_col = col(["name", "player"])
    pos_col = col(["position", "pos"])
    no_col = col(["no.", "no", "number", "jersey"])
    ht_col = col(["ht", "height"])
    wt_col = col(["wt", "weight"])
    yr_col = col(["yr", "year", "class"])
    top_col = col(["topspeed", "top speed", "top_speed"])

    if not name_col:
        st.error("speedsPosition.xlsx is missing a Name column.")
        return None

    roster = pd.DataFrame()
    roster["Player"] = speeds[name_col].astype(str)
    roster["Pos"] = speeds[pos_col] if pos_col else ""
    roster["No."] = speeds[no_col] if no_col else ""
    roster["Ht"] = speeds[ht_col] if ht_col else ""
    roster["Wt"] = speeds[wt_col] if wt_col else ""
    roster["Yr"] = speeds[yr_col] if yr_col else ""
    roster["TopSpeed"] = speeds[top_col] if top_col else None  # km/h

    roster["LastName"] = (
        roster["Player"]
        .str.strip()
        .str.split()
        .str[-1]
        .str.replace(".", "", regex=False)
    )

    roster = (
        roster.dropna(subset=["Player"])
        .drop_duplicates(subset=["Player"])
        .reset_index(drop=True)
    )
    return roster


# ---------- Small helpers ----------
def get_player_image(player_name: str, roster: pd.DataFrame) -> str | None:
    """
    Use LastName from roster to resolve headshots:
      PROJECT_ROOT/player_images/<LastName>.png|jpg|jpeg
    """
    root = Path(__file__).resolve().parent.parent
    img_dir = root / "player_images"
    if not img_dir.exists():
        return None

    row = roster[roster["Player"] == player_name]
    if not row.empty and "LastName" in row.columns:
        last = str(row["LastName"].iloc[0])
    else:
        last = str(player_name).strip().split()[-1]

    candidates = [last, last.lower(), last.capitalize()]

    for base in candidates:
        for ext in ["png", "jpg", "jpeg"]:
            candidate = img_dir / f"{base}.{ext}"
            if candidate.exists():
                return str(candidate)
    return None


def img_tag_from_file(path: str, css_class: str, width_px: int) -> str:
    """Return an <img> tag with base64-encoded data so we can fully control styling."""
    p = Path(path)
    try:
        data = p.read_bytes()
    except OSError:
        return ""
    b64 = base64.b64encode(data).decode("utf-8")
    ext = p.suffix.lower()
    mime = "image/png" if ext == ".png" else "image/jpeg"
    return (
        f'<img src="data:{mime};base64,{b64}" '
        f'class="{css_class}" style="width:{width_px}px;" />'
    )


def parse_height_to_inches(ht) -> float | None:
    """Convert a height string like 6'0 to inches for sorting."""
    if pd.isna(ht):
        return None
    s = str(ht)
    m = re.match(r"\s*(\d+)\s*'(\d+)", s)
    if not m:
        return None
    feet = int(m.group(1))
    inches = int(m.group(2))
    return feet * 12 + inches


def map_year_to_rank(year_str) -> float | None:
    """Map Fr./So./Jr./Sr./Gr. to a sortable rank."""
    if pd.isna(year_str):
        return None
    s = str(year_str).strip().replace(".", "")
    order = {
        "Fr": 1,
        "So": 2,
        "Jr": 3,
        "Sr": 4,
        "Gr": 5,
        "RFr": 1.5,
    }
    return order.get(s, None)


def header_with_icon(base: str, sort_choice: str, this_sort_label: str, ascending: bool) -> str:
    if sort_choice != this_sort_label:
        return base
    arrow = "▲" if ascending else "▼"
    return f"{base} {arrow}"


# ---------- Load GPS daily cache ----------
df = load_daily_cache()
if df is None or df.empty:
    st.warning(
        "No daily cache found.\n\n"
        "Run **futbolData.py** so it creates `reports/daily_cache.csv.gz`, "
        "then refresh this page."
    )
    enforce_calendar_white_text()
    st.stop()

if "Player" not in df.columns:
    st.error("No `Player` column found in daily cache.")
    enforce_calendar_white_text()
    st.stop()

# Column names (from your screenshot)
PLAYER_COL = "Player"
POS_COL = "Position"
DATE_COL = "date"
WEEK_COL = "WeekStart"
DIST_COL = "Total_Distance"     # km
HID_COL = "HID"                 # meters
ACC_COL = "Accelerations"
DEC_COL = "Decelerations"
MAXSPEED_COL = "MaxSpeed"       # km/h
PB_MS_COL = "PB_MaxSpeed"       # km/h
PB_PCT_COL = "%PB"
FLAG_COL = "Below90PB"

df_non_null = df.dropna(subset=[PLAYER_COL]).copy()
gps_players = sorted(df_non_null[PLAYER_COL].unique().tolist())
if not gps_players:
    st.info("No players found in the dataset.")
    enforce_calendar_white_text()
    st.stop()


# ---------- Load roster and align to GPS players ----------
roster = load_roster_from_speeds()
if roster is None:
    roster = (
        df_non_null.sort_values(PLAYER_COL)
        .drop_duplicates(subset=[PLAYER_COL])[[PLAYER_COL]]
        .reset_index(drop=True)
    )
    roster["Pos"] = ""
    roster["No."] = ""
    roster["Ht"] = ""
    roster["Wt"] = ""
    roster["Yr"] = ""
    roster["TopSpeed"] = None
    roster["LastName"] = roster[PLAYER_COL].str.split().str[-1]

# Only keep players present in GPS
roster = roster[roster["Player"].isin(gps_players)].reset_index(drop=True)

# Sorting helpers
roster["sort_No"] = pd.to_numeric(roster["No."], errors="coerce")
roster["sort_Name"] = roster["Player"].str.upper()
roster["sort_Ht"] = roster["Ht"].apply(parse_height_to_inches)
roster["sort_Wt"] = pd.to_numeric(roster["Wt"], errors="coerce")
roster["sort_Yr"] = roster["Yr"].apply(map_year_to_rank)

sort_label_to_col = {
    "Default ": None,
    "Number": "sort_No",
    "Name": "sort_Name",
    "Height": "sort_Ht",
    "Weight": "sort_Wt",
    "Year": "sort_Yr",
}

st.markdown("### Roster")
sc1, sc2 = st.columns([2, 1])
with sc1:
    sort_choice = st.selectbox("Sort roster by", list(sort_label_to_col.keys()), index=0)
with sc2:
    sort_dir_choice = st.radio("Order", ["Ascending", "Descending"], index=0, horizontal=True)

sort_col = sort_label_to_col[sort_choice]
ascending = sort_dir_choice == "Ascending"

if sort_col is None:
    roster = roster.sort_values(
        ["sort_No", "sort_Name"],
        ascending=[True, True],
        na_position="last",
    )
else:
    roster = roster.sort_values(
        [sort_col, "sort_Name"],
        ascending=[ascending, True],
        na_position="last",
    )

st.write("")

# Selected player lives in session_state
if "selected_player" not in st.session_state or st.session_state["selected_player"] not in gps_players:
    st.session_state["selected_player"] = roster["Player"].iloc[0]
selected_player = st.session_state["selected_player"]

# ---------- Layout: roster left, details right ----------
roster_col, detail_col = st.columns([3, 2])

# ===== LEFT: ROSTER TABLE =====
with roster_col:
    no_label = header_with_icon("No.", sort_choice, "Number", ascending)
    name_label = header_with_icon("Name", sort_choice, "Name", ascending)
    pos_label = "Pos"
    ht_label = header_with_icon("Ht", sort_choice, "Height", ascending)
    wt_label = header_with_icon("Wt", sort_choice, "Weight", ascending)
    yr_label = header_with_icon("Yr", sort_choice, "Year", ascending)

    st.markdown(
        f"""
<div class="roster-header-row">
  <div class="roster-header">{no_label}</div>
  <div class="roster-header"></div>
  <div class="roster-header">{name_label}</div>
  <div class="roster-header">{pos_label}</div>
  <div class="roster-header">{ht_label}</div>
  <div class="roster-header">{wt_label}</div>
  <div class="roster-header">{yr_label}</div>
</div>
""",
        unsafe_allow_html=True,
    )

    for _, row in roster.iterrows():
        p_name = row["Player"]
        rcols = st.columns([0.5, 0.8, 3.5, 0.7, 0.7, 0.7, 0.7])

        with rcols[0]:
            txt = row.get("No.", "—")
            txt = txt if pd.notna(txt) and str(txt).strip() != "" else "—"
            st.markdown(f'<div class="roster-row-text">{txt}</div>', unsafe_allow_html=True)

        with rcols[1]:
            img_path = get_player_image(p_name, roster)
            if img_path:
                html_img = img_tag_from_file(img_path, "roster-thumb", 40)
                st.markdown(html_img, unsafe_allow_html=True)
            else:
                st.markdown('<div class="roster-row-text">&nbsp;</div>', unsafe_allow_html=True)

        with rcols[2]:
            if st.button(p_name, key=f"player_btn_{p_name}", use_container_width=True):
                st.session_state["selected_player"] = p_name
                selected_player = p_name

        with rcols[3]:
            txt = row.get("Pos", "—")
            txt = txt if pd.notna(txt) and str(txt).strip() != "" else "—"
            st.markdown(f'<div class="roster-row-text">{txt}</div>', unsafe_allow_html=True)

        with rcols[4]:
            txt = row.get("Ht", "—")
            txt = txt if pd.notna(txt) and str(txt).strip() != "" else "—"
            st.markdown(f'<div class="roster-row-text">{txt}</div>', unsafe_allow_html=True)

        with rcols[5]:
            txt = row.get("Wt", "—")
            txt = txt if pd.notna(txt) and str(txt).strip() != "" else "—"
            st.markdown(f'<div class="roster-row-text">{txt}</div>', unsafe_allow_html=True)

        with rcols[6]:
            txt = row.get("Yr", "—")
            txt = txt if pd.notna(txt) and str(txt).strip() != "" else "—"
            st.markdown(f'<div class="roster-row-text">{txt}</div>', unsafe_allow_html=True)


# ===== RIGHT: DETAIL PANEL =====
with detail_col:
    # ----- FIFA card -----
    roster_row = roster[roster["Player"] == selected_player]
    num_txt = pos_txt = ht_txt = wt_txt = yr_txt = "—"
    top_kmh_txt = top_mph_txt = "—"

    if not roster_row.empty:
        rr = roster_row.iloc[0]
        num_txt = rr.get("No.", "—")
        pos_txt = rr.get("Pos", "—")
        ht_txt = rr.get("Ht", "—")
        wt_txt = rr.get("Wt", "—")
        yr_txt = rr.get("Yr", "—")
        top_val = rr.get("TopSpeed", None)  # km/h
        if pd.notna(top_val):
            top_kmh = float(top_val)
            top_mph = top_kmh * 0.621371
            top_kmh_txt = f"{top_kmh:.1f}"
            top_mph_txt = f"{top_mph:.1f}"

    img_path = get_player_image(selected_player, roster)

    st.markdown('<div class="fifa-card">', unsafe_allow_html=True)
    card_cols = st.columns([1, 2])

    with card_cols[0]:
        if img_path:
            fifa_img = img_tag_from_file(img_path, "fifa-headshot", 130)
            st.markdown(fifa_img, unsafe_allow_html=True)
        else:
            st.markdown("*(No image)*")

    with card_cols[1]:
        st.markdown(
            f'<div class="fifa-name">#{num_txt} {selected_player}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="fifa-meta-row"><span class="fifa-label">Position:</span> {pos_txt}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="fifa-meta-row"><span class="fifa-label">Height / Weight:</span> {ht_txt} / {wt_txt}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="fifa-meta-row"><span class="fifa-label">Year:</span> {yr_txt}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="fifa-meta-row"><span class="fifa-label">PB Top Speed (km/h):</span> {top_kmh_txt}</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="fifa-meta-row"><span class="fifa-label">PB Top Speed (mph):</span> {top_mph_txt}</div>',
            unsafe_allow_html=True,
        )

    st.markdown("</div>", unsafe_allow_html=True)

    st.subheader(f"{selected_player} — Detailed Stats")

    # --- Time window filters ---
    player_all = df[df[PLAYER_COL] == selected_player].copy()

    # Build week options from WeekStart
    weeks = []
    if WEEK_COL in player_all.columns:
        raw_weeks = (
            player_all.dropna(subset=[WEEK_COL])[WEEK_COL]
            .drop_duplicates()
            .tolist()
        )
        weeks = [pd.to_datetime(w, errors="coerce") for w in raw_weeks]
        weeks = [w for w in weeks if pd.notna(w)]
        weeks = sorted(weeks)

    f1, _ = st.columns([2, 1])
    with f1:
        options = ["Season (all)"]
        label_to_week = {}
        for ws in weeks:
            label = f"Week of {ws.date()}"
            options.append(label)
            label_to_week[label] = ws

        time_choice = st.selectbox("Time window", options, index=0)

    # Apply time window
    player_df = player_all.copy()
    if time_choice != "Season (all)" and WEEK_COL in player_df.columns:
        sel_week = label_to_week.get(time_choice)
        if sel_week is not None:
            ws_col = pd.to_datetime(player_df[WEEK_COL], errors="coerce")
            mask = ws_col.dt.normalize() == sel_week.normalize()
            player_df = player_df[mask]

    if player_df.empty:
        st.info("No days found for this player with the selected filters.")
        enforce_calendar_white_text()
    else:
        if DATE_COL in player_df.columns:
            player_df = player_df.sort_values(DATE_COL)

        # --- KPIs (season or week) ---
        k1, k2, k3, k4 = st.columns(4)

        # Days recorded
        if DATE_COL in player_df.columns:
            days_recorded = player_df[DATE_COL].dt.date.nunique()
            days_label = f"{days_recorded}"
        else:
            days_label = "—"

        # Distance (km) - already stored as km
        if DIST_COL in player_df.columns:
            dist_km = player_df[DIST_COL].sum()
            distance_label = f"{dist_km:,.1f} km"
        else:
            distance_label = "—"

        # Max speed (km/h -> mph)
        if MAXSPEED_COL in player_df.columns:
            max_speed_kmh = player_df[MAXSPEED_COL].max()
            if pd.notna(max_speed_kmh):
                max_speed_mph = max_speed_kmh * 0.621371
                max_speed_kmh_label = f"{max_speed_kmh:.1f} "
                max_speed_mph_label = f"{max_speed_mph:.1f} "
            else:
                max_speed_kmh_label = "—"
                max_speed_mph_label = "—"
        else:
            max_speed_kmh_label = "—"
            max_speed_mph_label = "—"

        with k1:
            st.metric("Days recorded", days_label)
        with k2:
            st.metric("Total distance (km)", distance_label)
        with k3:
            st.metric("Max speed (km/h)", max_speed_kmh_label)
        with k4:
            st.metric("Max speed (mph)", max_speed_mph_label)

        # --- Tabs ---
        tab_trend, tab_table, tab_profile = st.tabs(
            [" Trends", " Daily Table", " Player Profile"]
        )

        with tab_trend:
            st.subheader("Performance Trends")
            if DATE_COL in player_df.columns and DIST_COL in player_df.columns:
                trend = player_df.set_index(DATE_COL)
                trend["Distance_km"] = trend[DIST_COL]
                cols = ["Distance_km"]
                if MAXSPEED_COL in trend.columns:
                    trend["MaxSpeed_kmh"] = trend[MAXSPEED_COL]
                    cols.append("MaxSpeed_kmh")
                st.line_chart(trend[cols], height=320)
            else:
                st.info("Need `date` and `Total_Distance` columns to show trends.")

        # ===== UPDATED DAILY BREAKDOWN =====
        with tab_table:
            st.subheader("Daily Breakdown")

            # We do NOT show WeekStart here (only the date, no time)
            show_cols = [
                c
                for c in [
                    DATE_COL,
                    DIST_COL,
                    HID_COL,
                    ACC_COL,
                    DEC_COL,
                    MAXSPEED_COL,
                    PB_MS_COL,
                    PB_PCT_COL,
                    FLAG_COL,
                ]
                if c in player_df.columns
            ]

            if not show_cols:
                st.info("No daily columns available to display.")
            else:
                df_table = player_df[show_cols].copy()

                # Format date as date-only (no time)
                if DATE_COL in df_table.columns:
                    df_table[DATE_COL] = pd.to_datetime(
                        df_table[DATE_COL], errors="coerce"
                    ).dt.date

                # Pretty column headers
                col_renames = {
                    DATE_COL: "Date",
                    DIST_COL: "Total distance (km)",
                    HID_COL: "High-intensity distance (m)",
                    ACC_COL: "Accelerations",
                    DEC_COL: "Decelerations",
                    MAXSPEED_COL: "Max speed (km/h)",
                    PB_MS_COL: "PB max speed (km/h)",
                    PB_PCT_COL: "% of PB",
                    FLAG_COL: "Below 90% of PB?",
                }
                df_table = df_table.rename(
                    columns={k: v for k, v in col_renames.items() if k in df_table.columns}
                )

                # Optional: make Date the index (still date-only)
                if "Date" in df_table.columns:
                    df_table = df_table.set_index("Date")

                st.dataframe(df_table, use_container_width=True, height=350)

        with tab_profile:
            st.subheader("Player Profile")
            c1_prof, c2_prof = st.columns([1, 2])

            with c1_prof:
                st.write(f"**Name:** {selected_player}")

                if POS_COL in df.columns:
                    pos_series = df[df[PLAYER_COL] == selected_player][POS_COL].dropna()
                    pos = pos_series.mode().iloc[0] if not pos_series.mode().empty else "—"
                    st.write(f"**Position:** {pos}")
                else:
                    st.write("**Position:** —")

                status = "Available"
                if FLAG_COL in player_df.columns and (player_df[FLAG_COL] == True).any():
                    status = "Low PB exposure flagged"
                st.write(f"**Status:** {status}")

            with c2_prof:
                st.info("Radar chart / advanced profile can be added here later.")

# Keep date-pickers readable
enforce_calendar_white_text()
