# === futbolData.py (auto-archive + reports dir + roster PB/Position + Phase 0 daily cache) ===
# Generates BOTH:
#   1) One Excel per Monday–Sunday week: reports/Team_Report_YYYY-MM-DD.xlsx
#   2) One master Excel with ALL data:  reports/Team_Report_ALL.xlsx
#
# Features:
# - Writes all outputs to reports/
# - Skips reports/ (but scans archive/ folders too)
# - Auto-moves processed files from training/ and games/ into their local archive/ folder
# - Caches normalized rows so future runs don’t need archived raw files:
#     reports/master_normalized.csv.gz  (canonical all-rows table)
#     reports/processed_files.csv       (ledger: path,size,mtime,sha256,processed_at)
# - Uses PB (Personal Best / Max Speed) **only** from positions/speedsPosition.xlsx:
#     expected headers: Name, Top Speed, Position
# - Phase 0: writes a slim daily cache for dashboards/ML:
#     reports/daily_cache.csv.gz  (includes %PB + Position + IsGame + SessionCategory)
#
# Run:
#   pip install pandas xlsxwriter openpyxl
#   python futbolData.py /path/to/ROOT

import sys
import re
import csv
import shutil
import hashlib
from datetime import datetime
from pathlib import Path
import pandas as pd

# ---------- Options ----------
MAKE_MASTER = True
IGNORE_FILES_IN_ROOT = False  # kept for compatibility; we explicitly skip outputs/archives below

# ---------- New: path helpers / constants ----------
REPORTS_DIRNAME = "reports"
LEDGER_NAME = "processed_files.csv"
CACHE_NAME = "master_normalized.csv.gz"
POSITIONS_DIRNAME = "positions"
POSITIONS_FILE = "speedsPosition.xlsx"  # expected under positions/
ARCHIVE_DIR_HINTS = {"archive", "_archive", "archives"}

# ---------- Optional GUI picker ----------
try:
    import tkinter as tk
    from tkinter import filedialog
    USE_GUI = True
except Exception:
    USE_GUI = False

# ---------- Column detection for raw GPS files ----------
EXPECTED_COLUMNS = {
    "player": ["Player Name", "Player", "Athlete", "Full Name"],
    "session_date": ["Session Date", "Date"],
    "session_name": ["Session Name"],
    "session_type": ["Session Type", "Type"],
    "max_speed": ["Max Speed", "MaxSpeed", "Top Speed", "Maximum Speed"],
    "hid": ["High Intensity Distance", "High-Intensity Distance", "High Intensity Dist"],
    "sprints": ["No of Sprints", "Sprints"],
    "accels": ["Accelerations", "Accelerations Count"],
    "decels": ["Decelerations", "Decelerations Count"],
    "total_distance": ["Total Distance", "Distance", "Total Dist"],
}

# ---------- helpers ----------
def _ensure_reports_dir(root: Path) -> Path:
    outdir = root / REPORTS_DIRNAME
    outdir.mkdir(exist_ok=True)
    return outdir

def _is_in_reports_or_archive(path: Path, root: Path) -> bool:
    """
    Return True if the path is under reports/ (we never want to scan our own outputs).

    NOTE: We intentionally DO NOT skip 'archive' folders here so we can backfill
    all historical raw files from training/archive, games/archive, etc.
    """
    try:
        parts = [p.lower() for p in path.relative_to(root).parts]
    except Exception:
        parts = []
    if REPORTS_DIRNAME in parts:
        return True
    return False

def _hash_file(path: Path, block_size: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(block_size), b""):
            h.update(chunk)
    return h.hexdigest()

def _archive_destination(src: Path) -> Path:
    parent = src.parent / "archive"
    parent.mkdir(exist_ok=True)
    dst = parent / src.name
    if not dst.exists():
        return dst
    stem = src.stem
    suffix = src.suffix
    i = 1
    while True:
        candidate = parent / f"{stem}-{i}{suffix}"
        if not candidate.exists():
            return candidate
        i += 1

def _detect_col(df: pd.DataFrame, options):
    cols = list(df.columns)
    for opt in options:
        if opt in cols:
            return opt
    low_map = {str(c).lower(): c for c in cols}
    for opt in options:
        o = str(opt).lower()
        for lc, orig in low_map.items():
            if o in lc:
                return orig
    return None

def _opponent_from_session(name: str) -> str:
    if not isinstance(name, str):
        return ""
    s = name.strip()
    m = re.match(r"^(?:v|vs)\s+(.+)$", s, flags=re.IGNORECASE)
    opp = m.group(1) if m else s
    opp = re.split(r"\s+-\s+|\s*\(|\s*\|", opp)[0].strip()
    return opp

def _num(s):
    return pd.to_numeric(s, errors="coerce")

def _parse_date_series(series: pd.Series) -> pd.Series:
    dt = pd.to_datetime(series, errors="coerce", dayfirst=False)
    if dt.isna().mean() > 0.5:
        dt2 = pd.to_datetime(series, errors="coerce", dayfirst=True)
        dt = dt.fillna(dt2)
    return dt

def _load_one_csv(path: Path):
    try:
        df = pd.read_csv(path, dtype=object)
        return [df]
    except Exception:
        return []

def _load_one_excel(path: Path):
    try:
        xl = pd.ExcelFile(path)
    except Exception:
        return []
    frames = []
    for sh in xl.sheet_names:
        try:
            df = xl.parse(sh, dtype=object)
            frames.append(df)
        except Exception:
            continue
    return frames

def _normalize_frame(df: pd.DataFrame, source_name: str):
    if df is None or df.empty:
        return None
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    cols = {k: _detect_col(df, v) for k, v in EXPECTED_COLUMNS.items()}
    player_col = cols["player"]
    date_col   = cols["session_date"]
    if not player_col or not date_col:
        return None

    out = pd.DataFrame()
    out["Player"] = df[player_col].astype(str).str.strip()
    out["player_key"] = out["Player"].str.casefold()

    # Date → normalize to midnight (no time)
    out["date"] = _parse_date_series(df[date_col]).dt.normalize()

    if cols["session_name"]:
        sess_name = df[cols["session_name"]]
    else:
        sess_name = ""
    out["Session Name"] = sess_name if isinstance(sess_name, pd.Series) else pd.Series([sess_name] * len(out))

    if cols["session_type"]:
        sess_type = df[cols["session_type"]].astype(str)
    else:
        sess_type = out["Session Name"].str.contains(r"^(v|vs)\s", case=False, na=False) \
                    .map({True: "Gameday", False: "Training"})
    out["Session Type"] = sess_type
    out["Opponent"] = out["Session Name"].map(_opponent_from_session)

    out["Max Speed"] = _num(df[cols["max_speed"]]) if cols["max_speed"] else pd.NA
    out["High Intensity Distance"] = _num(df[cols["hid"]]) if cols["hid"] else pd.NA
    out["No of Sprints"] = _num(df[cols["sprints"]]) if cols["sprints"] else pd.NA
    out["Accelerations"] = _num(df[cols["accels"]]) if cols["accels"] else pd.NA
    out["Decelerations"] = _num(df[cols["decels"]]) if cols["decels"] else pd.NA
    out["Total Distance"] = _num(df[cols["total_distance"]]) if cols["total_distance"] else pd.NA

    out["Source File"] = source_name

    out = out.dropna(subset=["Player", "date"])
    return out

# ---------- Cache (canonical all-rows table) ----------
def _ledger_path(root: Path) -> Path:
    return _ensure_reports_dir(root) / LEDGER_NAME

def _cache_path(root: Path) -> Path:
    return _ensure_reports_dir(root) / CACHE_NAME

def _load_ledger(root: Path) -> pd.DataFrame:
    lp = _ledger_path(root)
    if not lp.exists():
        return pd.DataFrame(columns=["rel_path","size","mtime","sha256","processed_at"])
    return pd.read_csv(lp)

def _save_ledger(root: Path, df: pd.DataFrame):
    df.to_csv(_ledger_path(root), index=False)

def _load_cache(root: Path) -> pd.DataFrame:
    cp = _cache_path(root)
    if not cp.exists():
        return pd.DataFrame()
    return pd.read_csv(cp)

def _append_cache(root: Path, new_rows: pd.DataFrame):
    cp = _cache_path(root)
    _ensure_reports_dir(root)
    if new_rows is None or new_rows.empty:
        return
    if not cp.exists():
        new_rows.to_csv(cp, index=False)
    else:
        existing = pd.read_csv(cp)
        full = pd.concat([existing, new_rows], ignore_index=True)
        full.to_csv(cp, index=False)

# ---------- Build/extend cache from NEW files then return full DF ----------
RAW_EXTS = {".csv", ".xlsx", ".xls"}

def build_full_from_cache(root: Path) -> pd.DataFrame:
    ledger = _load_ledger(root)
    cache_df = _load_cache(root)

    new_rows_list = []

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if _is_in_reports_or_archive(path, root):
            continue
        if path.suffix.lower() not in RAW_EXTS:
            continue

        rel = str(path.relative_to(root))
        size = path.stat().st_size
        mtime = int(path.stat().st_mtime)
        sha = _hash_file(path)

        # skip if we already processed a file with this sha (content), regardless of path
        if not ledger.empty and (ledger["sha256"] == sha).any():
            continue

        # load & normalize
        dfs = _load_one_csv(path) if path.suffix.lower() == ".csv" else _load_one_excel(path)
        got_any = False
        for df in dfs:
            norm = _normalize_frame(df, source_name=path.name)
            if norm is not None and not norm.empty:
                new_rows_list.append(norm)
                got_any = True

        # if success, move to archive (if not already in an archive folder) and record ledger
        if got_any:
            try:
                parts = [p.lower() for p in path.relative_to(root).parts]
            except Exception:
                parts = []
            if not any("archive" in p for p in parts):
                dst = _archive_destination(path)
                try:
                    shutil.move(str(path), str(dst))
                except Exception:
                    pass

            ledger = pd.concat(
                [
                    ledger,
                    pd.DataFrame([{
                        "rel_path": rel,
                        "size": size,
                        "mtime": mtime,
                        "sha256": sha,
                        "processed_at": datetime.now().isoformat(timespec="seconds"),
                    }])
                ],
                ignore_index=True
            )

    if new_rows_list:
        new_rows = pd.concat(new_rows_list, ignore_index=True)
        _append_cache(root, new_rows)
        _save_ledger(root, ledger)
        cache_df = pd.concat([cache_df, new_rows], ignore_index=True)

    # Standardize date dtype
    if not cache_df.empty:
        cache_df["date"] = pd.to_datetime(cache_df["date"], errors="coerce").dt.normalize()
        cache_df = cache_df.dropna(subset=["date"])

    return cache_df

# ---------- core rollups ----------
def compute_daily_from_full(full: pd.DataFrame) -> pd.DataFrame:
    """
    Daily rollups per player/day, plus IsGame + SessionCategory.
    """
    if full is None or full.empty:
        return pd.DataFrame(
            columns=[
                "player_key", "Player", "date",
                "HID", "Sprints", "Accelerations", "Decelerations",
                "Total_Distance", "MaxSpeed",
                "IsGame", "SessionCategory",
                "WeekStart", "WeekEnd",
            ]
        )

    tmp = full.copy()
    stype = tmp.get("Session Type", pd.Series("", index=tmp.index)).astype(str)
    tmp["__IsGameRow"] = stype.str.contains(r"\bgameday\b", case=False, na=False)

    daily = (
        tmp.groupby(["player_key", "Player", "date"], dropna=False)
           .agg(
               HID=("High Intensity Distance", "sum"),
               Sprints=("No of Sprints", "sum"),
               Accelerations=("Accelerations", "sum"),
               Decelerations=("Decelerations", "sum"),
               Total_Distance=("Total Distance", "sum"),
               MaxSpeed=("Max Speed", "max"),
               IsGame=("__IsGameRow", "any"),
           )
           .reset_index()
    )

    daily["IsGame"] = daily["IsGame"].fillna(False).astype(bool)
    daily["SessionCategory"] = daily["IsGame"].map({True: "Game", False: "Training"})

    daily["WeekStart"] = (daily["date"] - pd.to_timedelta(daily["date"].dt.weekday, unit="D")).dt.normalize()
    daily["WeekEnd"] = daily["WeekStart"] + pd.to_timedelta(6, unit="D")
    return daily

def recompute_weekly_from_daily(daily: pd.DataFrame) -> pd.DataFrame:
    if daily.empty:
        return pd.DataFrame(columns=[
            "player_key","Player","WeekStart","HID","Sprints","Accelerations","Decelerations",
            "Total_Distance","MaxSpeed","Days_Recorded","Days_Below90PB","Avg_%PB","Best_%PB"
        ])
    weekly = (
        daily.groupby(["player_key", "Player", "WeekStart"], dropna=False)
             .agg(
                HID=("HID", "sum"),
                Sprints=("Sprints", "sum"),
                Accelerations=("Accelerations", "sum"),
                Decelerations=("Decelerations", "sum"),
                Total_Distance=("Total_Distance", "sum"),
                MaxSpeed=("MaxSpeed", "max"),
                Days_Recorded=("date", "nunique"),
                Days_Below90PB=("Below90PB", "sum"),
                **{"Avg_%PB": ("%PB", "mean"), "Best_%PB": ("%PB", "max")}
             )
             .reset_index()
    )
    weekly["Avg_%PB"] = weekly["Avg_%PB"].round(1)
    weekly["Best_%PB"] = weekly["Best_%PB"].round(1)
    return weekly

def per_game_view_with_roster(full: pd.DataFrame) -> pd.DataFrame:
    stype = full.get("Session Type", pd.Series("", index=full.index)).astype(str)
    games = full.loc[stype.str.contains(r"\bgameday\b", case=False, na=False)].copy()
    if games.empty:
        return pd.DataFrame()
    per_game = (
        games.groupby(["player_key", "Player", "date", "Opponent"], dropna=False)
             .agg(
                HID=("High Intensity Distance", "sum"),
                Sprints=("No of Sprints", "sum"),
                Accelerations=("Accelerations", "sum"),
                Decelerations=("Decelerations", "sum"),
                Total_Distance=("Total Distance", "sum"),
                MaxSpeed=("Max Speed", "max"),
             )
             .reset_index()
    )
    return per_game

def compute_training_daily(full: pd.DataFrame) -> pd.DataFrame:
    stype = full.get("Session Type", pd.Series("", index=full.index)).astype(str)
    sname = full.get("Session Name", pd.Series("", index=full.index)).astype(str)

    is_game = stype.str.contains(r"\bgameday\b", case=False, na=False)
    looks_like_training = (
        stype.str.contains(r"(practice|training)", case=False, na=False) |
        sname.str.contains(r"(practice|training)", case=False, na=False)
    )
    is_training = looks_like_training & (~is_game)

    td = (
        full.loc[is_training]
            .groupby(["player_key", "Player", "date"], dropna=False)
            .agg(
                HID=("High Intensity Distance", "sum"),
                Sprints=("No of Sprints", "sum"),
                Accelerations=("Accelerations", "sum"),
                Decelerations=("Decelerations", "sum"),
                Total_Distance=("Total Distance", "sum"),
                MaxSpeed=("Max Speed", "max"),
            )
            .reset_index()
    )
    return td

def player_summary_lifetime(daily: pd.DataFrame) -> pd.DataFrame:
    if daily.empty:
        return pd.DataFrame(columns=["player_key","Player","PB_MaxSpeed","Best_Daily_MaxSpeed","Avg_Daily_%PB","Days_Recorded","Position"])
    ps = (
        daily.groupby(["player_key", "Player","Position"], dropna=False)
             .agg(
                PB_MaxSpeed=("PB_MaxSpeed", "max"),
                Best_Daily_MaxSpeed=("MaxSpeed", "max"),
                **{"Avg_Daily_%PB": ("%PB", "mean")},
                Days_Recorded=("date", "nunique"),
             )
             .reset_index()
    )
    ps["Avg_Daily_%PB"] = ps["Avg_Daily_%PB"].round(1)
    return ps

# ---------- session counts ----------
def _weekly_session_counts(full: pd.DataFrame, week_start: pd.Timestamp) -> pd.DataFrame:
    wstart = pd.to_datetime(week_start).normalize()
    wend   = wstart + pd.to_timedelta(6, unit="D")
    in_week = full[(full["date"] >= wstart) & (full["date"] <= wend)].copy()
    if in_week.empty:
        return pd.DataFrame(columns=["player_key","Player",
                                     "Total sessions(Games and training)",
                                     "Total training sessions",
                                     "Total games"])
    sess_occ = (
        in_week.groupby(["player_key", "Player", "date", "Session Name", "Session Type"], dropna=False)
               .size()
               .reset_index(name="occ")
    )
    total_all = (
        sess_occ.groupby(["player_key", "Player"], dropna=False)["occ"]
                .size()
                .rename("Total sessions(Games and training)")
                .reset_index()
    )
    is_training = sess_occ["Session Type"].str.contains(r"(practice|training)", case=False, na=False) & \
                  (~sess_occ["Session Type"].str.contains(r"\bgameday\b", case=False, na=False))
    total_train = (
        sess_occ.loc[is_training]
                .groupby(["player_key", "Player"], dropna=False)["occ"]
                .size()
                .rename("Total training sessions")
                .reset_index()
    )
    is_game = sess_occ["Session Type"].str.contains(r"\bgameday\b", case=False, na=False)
    total_games = (
        sess_occ.loc[is_game]
                .groupby(["player_key", "Player"], dropna=False)["occ"]
                .size()
                .rename("Total games")
                .reset_index()
    )
    out = total_all.merge(total_train, on=["player_key","Player"], how="left") \
                   .merge(total_games, on=["player_key","Player"], how="left")
    for c in ["Total sessions(Games and training)", "Total training sessions", "Total games"]:
        out[c] = out[c].fillna(0).astype(int)
    return out

def _overall_session_counts(full: pd.DataFrame) -> pd.DataFrame:
    if full.empty:
        return pd.DataFrame(columns=["player_key","Player",
                                     "Total sessions(Games and training)",
                                     "Total training sessions",
                                     "Total games"])
    sess_occ = (
        full.groupby(["player_key", "Player", "date", "Session Name", "Session Type"], dropna=False)
            .size().reset_index(name="occ")
    )
    total_all = sess_occ.groupby(["player_key","Player"], dropna=False)["occ"].size() \
                        .rename("Total sessions(Games and training)").reset_index()
    is_training = sess_occ["Session Type"].str.contains(r"(practice|training)", case=False, na=False) & \
                  (~sess_occ["Session Type"].str.contains(r"\bgameday\b", case=False, na=False))
    total_train = sess_occ.loc[is_training].groupby(["player_key","Player"], dropna=False)["occ"].size() \
                        .rename("Total training sessions").reset_index()
    is_game = sess_occ["Session Type"].str.contains(r"\bgameday\b", case=False, na=False)
    total_games = sess_occ.loc[is_game].groupby(["player_key","Player"], dropna=False)["occ"].size() \
                        .rename("Total games").reset_index()
    out = total_all.merge(total_train, on=["player_key","Player"], how="left") \
                   .merge(total_games, on=["player_key","Player"], how="left")
    for c in ["Total sessions(Games and training)", "Total training sessions", "Total games"]:
        out[c] = out[c].fillna(0).astype(int)
    return out

# ---------- Excel formatting ----------
def _add_formats(book):
    fmt_header  = book.add_format({"bold": True, "bg_color": "#000000", "font_color": "#FFFFFF", "border": 1})
    fmt_alt     = book.add_format({"bg_color": "#FAFAFA"})
    fmt_one_dec = book.add_format({"num_format": "0.0"})
    fmt_date    = book.add_format({"num_format": "mm/dd/yy"})
    fmt_true    = book.add_format({"bg_color": "#C6EFCE"})
    fmt_false   = book.add_format({"bg_color": "#FFF2CC"})
    fmt_lowpb   = book.add_format({"bg_color": "#F8CBAD"})
    return fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb

def _format_ws(ws, df, book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb):
    ws.set_row(0, None, fmt_header)
    ws.freeze_panes(1, 0)
    # Autosize
    for cidx, col in enumerate(df.columns):
        vals = df[col].astype(str).head(200).tolist()
        base = max([len(str(col))] + [len(v) for v in vals]) + 2
        width = max(14, min(50, base))
        ws.set_column(cidx, cidx, width)
    # Zebra
    for r in range(1, len(df) + 1):
        if r % 2 == 0:
            ws.set_row(r, None, fmt_alt)
    # %PB formatting + rules
    if "%PB" in df.columns:
        c = df.columns.get_loc("%PB")
        ws.conditional_format(1, c, len(df), c, {"type": "3_color_scale"})
        ws.set_column(c, c, None, fmt_one_dec)
        ws.conditional_format(1, c, len(df), c, {'type': 'cell', 'criteria': '<', 'value': 85, 'format': fmt_lowpb})
    # Date columns
    for colname in ["date", "WeekStart", "WeekEnd"]:
        if colname in df.columns:
            c = df.columns.get_loc(colname)
            ws.set_column(c, c, None, fmt_date)
    # Boolean highlight
    if "Below90PB" in df.columns:
        c = df.columns.get_loc("Below90PB")
        ws.conditional_format(1, c, len(df), c, {'type': 'cell', 'criteria': '==', 'value': True,  'format': fmt_true})
        ws.conditional_format(1, c, len(df), c, {'type': 'cell', 'criteria': '==', 'value': False, 'format': fmt_false})

def _apply_autofilter(ws, df):
    if df.empty:
        return
    last_row = len(df)
    last_col = len(df.columns) - 1
    ws.autofilter(0, 0, last_row, last_col)

def _drop_player_key(df: pd.DataFrame) -> pd.DataFrame:
    return df.drop(columns=["player_key"], errors="ignore")

# --- write-safe conversion of dates to TEXT for Excel ---
def _dates_to_text(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in ["date", "WeekStart", "WeekEnd"]:
        if col in out.columns:
            if pd.api.types.is_datetime64_any_dtype(out[col]):
                out[col] = out[col].dt.strftime("%m/%d/%y")
            else:
                try:
                    parsed = pd.to_datetime(out[col], errors="coerce")
                    mask = parsed.notna()
                    out.loc[mask, col] = parsed.loc[mask].dt.strftime("%m/%d/%y")
                except Exception:
                    pass
    return out

def _add_index_sheet(xw, week_has_per_game: bool):
    sh = xw.book.add_worksheet("Index")
    sh.write(0, 0, "Jump to:")
    sh.write_url(1, 0, "internal:'Daily_Report'!A1", string="Daily_Report")
    sh.write_url(2, 0, "internal:'Weekly_Report'!A1", string="Weekly_Report")
    sh.write_url(3, 0, "internal:'Player_Summary'!A1", string="Player_Summary")
    if week_has_per_game:
        sh.write_url(4, 0, "internal:'Per_Game_Report'!A1", string="Per_Game_Report")
    sh.set_column(0, 0, 26)

def _coach_overview_df(full: pd.DataFrame, daily_w: pd.DataFrame, week_start: pd.Timestamp) -> pd.DataFrame:
    wstart = pd.to_datetime(week_start).normalize()
    wend = wstart + pd.to_timedelta(6, unit="D")
    in_week = full[(full["date"] >= wstart) & (full["date"] <= wend)].copy()

    team_sessions = in_week.drop_duplicates(subset=["date", "Session Name", "Session Type"])
    n_all_sessions = len(team_sessions)
    n_games = team_sessions["Session Type"].str.contains(r"\bgameday\b", case=False, na=False).sum()
    n_training = n_all_sessions - n_games

    unique_players = in_week["player_key"].nunique()
    avg_pb = round(daily_w["%PB"].mean(), 1) if not daily_w.empty else float("nan")
    below90_days = int(daily_w["Below90PB"].sum()) if not daily_w.empty else 0

    return pd.DataFrame({
        "Week Start":[wstart.date()],
        "Week End":[(wend).date()],
        "Total Sessions":[n_all_sessions],
        "Training Sessions":[int(n_training)],
        "Games":[int(n_games)],
        "Unique Players":[int(unique_players)],
        "Avg %PB (player-days)":[avg_pb],
        "Player-days <90%PB":[below90_days],
    })

# ---------- Phase 0: daily cache export ----------
def _save_daily_cache(root: Path, daily: pd.DataFrame):
    """
    Save a slim daily table with %PB and Position for downstream apps.
    Writes: reports/daily_cache.csv.gz
    """
    outdir = _ensure_reports_dir(root)
    if daily is None or daily.empty:
        cols = [
            "player_key","Player","Position",
            "date","WeekStart",
            "HID","Total_Distance","No of Sprints","Accelerations","Decelerations",
            "MaxSpeed","PB_MaxSpeed","%PB","Below90PB",
            "IsGame","SessionCategory"
        ]
        pd.DataFrame(columns=cols).to_csv(outdir / "daily_cache.csv.gz", index=False, compression="infer")
        return

    keep_cols = [
        "player_key","Player","Position",
        "date","WeekStart",
        "HID","Total_Distance","No of Sprints","Accelerations","Decelerations",
        "MaxSpeed","PB_MaxSpeed","%PB","Below90PB",
        "IsGame","SessionCategory"
    ]
    has = [c for c in keep_cols if c in daily.columns]
    daily_out = daily[has].copy()
    daily_out["date"] = pd.to_datetime(daily_out["date"], errors="coerce").dt.normalize()
    daily_out["WeekStart"] = pd.to_datetime(daily_out["WeekStart"], errors="coerce").dt.normalize()
    daily_out.to_csv(outdir / "daily_cache.csv.gz", index=False, compression="infer")

# ---------- writers ----------
def write_week_file(root: Path, week_start: pd.Timestamp, daily, weekly, per_game, player_summary_all, train_daily, full):
    outdir = _ensure_reports_dir(root)

    week_mask = daily["WeekStart"] == week_start
    daily_w = daily.loc[week_mask].sort_values(["date", "Player"]).copy()
    weekly_w = weekly.loc[weekly["WeekStart"] == week_start].sort_values(["Player"]).copy()

    wstart = pd.to_datetime(week_start).normalize()
    wend = wstart + pd.to_timedelta(6, unit="D")
    if per_game is not None and not per_game.empty:
        per_game_w = per_game.loc[(per_game["date"] >= wstart) & (per_game["date"] <= wend)] \
                               .sort_values(["date", "Opponent", "Player"]).copy()
    else:
        per_game_w = pd.DataFrame()

    # per-player session counts on Weekly_Report
    counts = _weekly_session_counts(full, week_start)
    weekly_w = weekly_w.merge(counts, on=["player_key","Player"], how="left")
    for c in ["Total sessions(Games and training)", "Total training sessions", "Total games"]:
        if c not in weekly_w.columns:
            weekly_w[c] = 0
        weekly_w[c] = weekly_w[c].fillna(0).astype(int)

    out_path = outdir / f"Team_Report_{week_start.date()}.xlsx"

    with pd.ExcelWriter(out_path, engine="xlsxwriter") as xw:
        fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb = _add_formats(xw.book)

        # Index
        _add_index_sheet(xw, week_has_per_game=not per_game_w.empty)

        # Coach Overview
        cov = _coach_overview_df(full, daily_w, week_start)
        cov = _drop_player_key(cov)
        cov_out = _dates_to_text(cov)
        cov_out.to_excel(xw, sheet_name="Coach_Overview", index=False)
        _format_ws(xw.sheets["Coach_Overview"], cov_out, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
        _apply_autofilter(xw.sheets["Coach_Overview"], cov_out)

        # Daily
        daily_w_out = _dates_to_text(_drop_player_key(daily_w))
        daily_w_out.to_excel(xw, sheet_name="Daily_Report", index=False)
        _format_ws(xw.sheets["Daily_Report"], daily_w_out, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
        _apply_autofilter(xw.sheets["Daily_Report"], daily_w_out)

        # Weekly
        weekly_w_out = _dates_to_text(_drop_player_key(weekly_w))
        weekly_w_out.to_excel(xw, sheet_name="Weekly_Report", index=False)
        _format_ws(xw.sheets["Weekly_Report"], weekly_w_out, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
        _apply_autofilter(xw.sheets["Weekly_Report"], weekly_w_out)

        # Per Game
        if not per_game_w.empty:
            per_game_w_out = _dates_to_text(_drop_player_key(per_game_w))
            per_game_w_out.to_excel(xw, sheet_name="Per_Game_Report", index=False)
            _format_ws(xw.sheets["Per_Game_Report"], per_game_w_out, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
            _apply_autofilter(xw.sheets["Per_Game_Report"], per_game_w_out)

        # Week-specific Player_Summary
        wk = daily.loc[daily["WeekStart"] == wstart].copy()
        if wk.empty:
            week_ps = pd.DataFrame(columns=["player_key","Player","PB_MaxSpeed","Best_Daily_MaxSpeed","Avg_Daily_%PB","Position"])
        else:
            wk = wk.drop_duplicates(subset=["player_key", "date"])
            week_ps = (
                wk.groupby(["player_key", "Player","Position"], dropna=False)
                  .agg(
                      PB_MaxSpeed=("PB_MaxSpeed", "max"),
                      Best_Daily_MaxSpeed=("MaxSpeed", "max"),
                      **{"Avg_Daily_%PB": ("%PB", "mean")}
                  )
                  .reset_index()
            )
            week_ps["Avg_Daily_%PB"] = week_ps["Avg_Daily_%PB"].round(1)

        # Add per-player session totals
        week_counts = _weekly_session_counts(full, week_start)
        week_ps = week_ps.merge(week_counts, on=["player_key","Player"], how="left")
        for c in ["Total sessions(Games and training)", "Total training sessions", "Total games"]:
            if c not in week_ps.columns:
                week_ps[c] = 0
            week_ps[c] = week_ps[c].fillna(0).astype(int)

        ps_sorted = _drop_player_key(week_ps).sort_values("Player")
        ps_sorted.to_excel(xw, sheet_name="Player_Summary", index=False)
        _format_ws(xw.sheets["Player_Summary"], ps_sorted, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
        _apply_autofilter(xw.sheets["Player_Summary"], ps_sorted)

        # Day_ sheets (per day)
        all_dates = sorted(daily_w["date"].dt.normalize().unique())
        for d in all_dates:
            day_df = daily_w.loc[daily_w["date"].dt.normalize() == pd.to_datetime(d)].sort_values("Player").copy()
            if day_df.empty:
                continue
            sheet_name = f"Day_{pd.to_datetime(d).strftime('%m-%d')}"[:31]
            i = 2
            while sheet_name in xw.sheets:
                sheet_name = f"Day_{pd.to_datetime(d).strftime('%m-%d')}_{i}"[:31]
                i += 1
            day_out = _dates_to_text(_drop_player_key(day_df))
            day_out.to_excel(xw, sheet_name=sheet_name, index=False)
            _format_ws(xw.sheets[sheet_name], day_out, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
            _apply_autofilter(xw.sheets[sheet_name], day_out)

    return str(out_path)

def write_master_file(root: Path, daily, weekly, per_game, player_summary_all, full: pd.DataFrame):
    outdir = _ensure_reports_dir(root)
    out_path = outdir / "Team_Report_ALL.xlsx"

    overall_counts = _overall_session_counts(full)
    ps_all = player_summary_all.merge(overall_counts, on=["player_key","Player"], how="left")
    for c in ["Total sessions(Games and training)", "Total training sessions", "Total games"]:
        if c not in ps_all.columns:
            ps_all[c] = 0
        ps_all[c] = ps_all[c].fillna(0).astype(int)

    with pd.ExcelWriter(out_path, engine="xlsxwriter") as xw:
        fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb = _add_formats(xw.book)

        # Index
        _add_index_sheet(xw, week_has_per_game=not per_game.empty if isinstance(per_game, pd.DataFrame) else False)

        daily_sorted = _drop_player_key(daily).sort_values(["date", "Player"])
        daily_sorted_out = _dates_to_text(daily_sorted)
        daily_sorted_out.to_excel(xw, sheet_name="Daily_Report", index=False)
        _format_ws(xw.sheets["Daily_Report"], daily_sorted_out, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
        _apply_autofilter(xw.sheets["Daily_Report"], daily_sorted_out)

        weekly_sorted = _drop_player_key(weekly).sort_values(["WeekStart", "Player"])
        weekly_sorted_out = _dates_to_text(weekly_sorted)
        weekly_sorted_out.to_excel(xw, sheet_name="Weekly_Report", index=False)
        _format_ws(xw.sheets["Weekly_Report"], weekly_sorted_out, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
        _apply_autofilter(xw.sheets["Weekly_Report"], weekly_sorted_out)

        if per_game is not None and not per_game.empty:
            per_game_sorted = _drop_player_key(per_game).sort_values(["date", "Opponent", "Player"])
            per_game_sorted_out = _dates_to_text(per_game_sorted)
            per_game_sorted_out.to_excel(xw, sheet_name="Per_Game_Report", index=False)
            _format_ws(xw.sheets["Per_Game_Report"], per_game_sorted_out, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
            _apply_autofilter(xw.sheets["Per_Game_Report"], per_game_sorted_out)

        ps_sorted = _drop_player_key(ps_all).sort_values("Player")
        ps_sorted.to_excel(xw, sheet_name="Player_Summary", index=False)  # no date cols in this one
        _format_ws(xw.sheets["Player_Summary"], ps_sorted, xw.book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
        _apply_autofilter(xw.sheets["Player_Summary"], ps_sorted)

    return str(out_path)

# ---------- Roster: PB + Position (PB from roster ONLY) ----------
def load_roster_pb_and_position(root: Path) -> pd.DataFrame:
    f = (root / POSITIONS_DIRNAME / POSITIONS_FILE)
    if not f.exists():
        return pd.DataFrame(columns=["player_key","PB_MaxSpeed","Position"])
    try:
        df = pd.read_excel(f, dtype=object)
    except Exception:
        return pd.DataFrame(columns=["player_key","PB_MaxSpeed","Position"])

    cols = [str(c).strip() for c in df.columns]
    df.columns = cols
    name_col = "Name" if "Name" in cols else None
    top_col = "Top Speed" if "Top Speed" in cols else None
    pos_col = "Position" if "Position" in cols else None
    if not name_col or not top_col:
        return pd.DataFrame(columns=["player_key","PB_MaxSpeed","Position"])

    out = pd.DataFrame()
    out["Player"] = df[name_col].astype(str).str.strip()
    out["player_key"] = out["Player"].str.casefold()
    out["PB_MaxSpeed"] = pd.to_numeric(df[top_col], errors="coerce")
    out["Position"] = df[pos_col].astype(str).str.strip() if pos_col else ""
    out = out.dropna(subset=["player_key"])
    out = out.drop_duplicates(subset=["player_key"], keep="last")
    return out[["player_key","PB_MaxSpeed","Position"]]

def apply_roster_pb_and_position(daily: pd.DataFrame,
                                 per_game: pd.DataFrame,
                                 train_daily: pd.DataFrame,
                                 full: pd.DataFrame,
                                 roster: pd.DataFrame):
    # Merge PB + Position from roster into daily/per_game/train_daily
    for df in [daily, per_game, train_daily]:
        if df is None or df.empty:
            continue
        merged = df.merge(roster, on="player_key", how="left", suffixes=("","_roster"))
        if "PB_MaxSpeed_roster" in merged.columns:
            merged["PB_MaxSpeed"] = merged["PB_MaxSpeed_roster"]
            merged.drop(columns=["PB_MaxSpeed_roster"], inplace=True)
        if "Position_roster" in merged.columns:
            merged["Position"] = merged["Position_roster"]
            merged.drop(columns=["Position_roster"], inplace=True)
        if "MaxSpeed" in merged.columns and "PB_MaxSpeed" in merged.columns:
            merged["%PB"] = (merged["MaxSpeed"] / merged["PB_MaxSpeed"] * 100).round(1)
            merged["Below90PB"] = merged["%PB"] < 90.0
        df.drop(df.index, inplace=True)
        for col in merged.columns:
            df[col] = merged[col]

    # Update 'full' with Position for convenience (optional)
    if full is not None and not full.empty and roster is not None and not roster.empty:
        full.drop(columns=["Position"], errors="ignore", inplace=True)
        full = full.merge(roster[["player_key","Position"]], on="player_key", how="left")

    return daily, per_game, train_daily, full

# ---------- main ----------
def main():
    # Pick root folder
    if USE_GUI and len(sys.argv) < 2:
        root = tk.Tk()
        root.withdraw()
        print("Select the ROOT folder (contains all your data files) …")
        root_dir = filedialog.askdirectory(title="Select ROOT folder")
        if not root_dir:
            print("No folder selected. Exiting.")
            sys.exit(1)
        ROOT = Path(root_dir)
    else:
        if len(sys.argv) < 2:
            print("Usage: python futbolData.py /path/to/ROOT")
            sys.exit(1)
        ROOT = Path(sys.argv[1])

    if not ROOT.exists():
        print(f"Root not found: {ROOT}")
        sys.exit(1)

    _ensure_reports_dir(ROOT)

    print(f"Scanning for NEW files under {ROOT} … (csv/xlsx/xls)")
    full = build_full_from_cache(ROOT)
    if full.empty:
        print("No usable data found in cache or new files. Ensure raw files include 'Session Date' and 'Player' columns.")
        sys.exit(1)

    # Core rollups from cache
    print("Computing daily rollups …")
    daily = compute_daily_from_full(full)
    train_daily = compute_training_daily(full)
    per_game = per_game_view_with_roster(full)

    # Load roster PB + Position and apply (PB from roster ONLY)
    print("Applying roster PB + Position from positions/speedsPosition.xlsx …")
    roster = load_roster_pb_and_position(ROOT)
    if roster.empty:
        print("WARNING: positions/speedsPosition.xlsx not found or missing headers (Name, Top Speed). %PB/Position will be missing.")
        roster = pd.DataFrame(columns=["player_key","PB_MaxSpeed","Position"])

    # Apply to daily/per_game/train_daily
    daily, per_game, train_daily, full = apply_roster_pb_and_position(daily, per_game, train_daily, full, roster)

    # Now that daily has %PB/Below90PB with roster PB, compute weekly from daily
    print("Computing weekly rollups …")
    weekly = recompute_weekly_from_daily(daily)

    # ---- Phase 0: persist daily cache ----
    print("Saving daily cache for dashboards/ML …")
    _save_daily_cache(ROOT, daily)

    # Player summary (lifetime) using roster PB already in daily
    player_summary_all = player_summary_lifetime(daily)
    # Merge Position (ensure present)
    if "Position" not in player_summary_all.columns:
        player_summary_all["Position"] = ""
    if not roster.empty:
        player_summary_all = player_summary_all.merge(
            roster[["player_key","Position"]],
            on="player_key",
            how="left",
            suffixes=("","_r")
        )
        if "Position_r" in player_summary_all.columns:
            player_summary_all["Position"] = player_summary_all["Position"].fillna(player_summary_all["Position_r"])
            player_summary_all.drop(columns=["Position_r"], inplace=True)

    # Master (ALL)
    if MAKE_MASTER:
        print("Writing master file (ALL) …")
        write_master_file(ROOT, daily, weekly, per_game, player_summary_all, full)

    # One file per Monday-start week
    week_starts = sorted(pd.to_datetime(weekly["WeekStart"].dropna().unique()))
    out_files = []
    for ws in week_starts:
        print(f"Writing week: {ws.date()} …")
        path = write_week_file(ROOT, ws, daily, weekly, per_game, player_summary_all, train_daily, full)
        out_files.append(path)

    print("Done. Created in reports/:")
    if MAKE_MASTER:
        print(" - Team_Report_ALL.xlsx")
    for p in out_files:
        print(" -", Path(p).name)
    print(" - daily_cache.csv.gz")

if __name__ == "__main__":
    main()
