#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations
import argparse, hashlib, json, re, shutil, sys, time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd

from futbolData import (
    validate_and_process_training_csv,
    validate_and_process_game_csv,
)

BASE = Path(__file__).resolve().parent
TRAIN_DIR = BASE / "training"
GAMES_DIR  = BASE / "games"
REPORTS_DIR = BASE / "reports"
STATE_FILE = BASE / ".processed_files.json"
BACKUP_DIR = REPORTS_DIR / "_backups"
ALL_WB     = REPORTS_DIR / "Team_Report_ALL.xlsx"

TRAINING_FILENAME_RE = re.compile(r"^(?P<mm>\d{1,2})_(?P<dd>\d{1,2})_Training_?\.csv$", re.I)
GAME_FILENAME_RE     = re.compile(r"^v_(?P<opponent>.+?)\.csv$", re.I)

def log(msg: str)->None:
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}")

def sha1(path: Path, chunk: int = 1024 * 1024)->str:
    h=hashlib.sha1()
    with path.open("rb") as f:
        while True:
            b=f.read(chunk)
            if not b: break
            h.update(b)
    return h.hexdigest()

def load_state()->Dict[str,Dict]:
    if STATE_FILE.exists():
        try: return json.loads(STATE_FILE.read_text())
        except Exception: log("State file corrupted; starting fresh.")
    return {}

def save_state(state: Dict[str,Dict])->None:
    tmp=STATE_FILE.with_suffix(".tmp"); tmp.write_text(json.dumps(state, indent=2)); tmp.replace(STATE_FILE)

def ensure_dirs()->None:
    for d in (TRAIN_DIR,GAMES_DIR,REPORTS_DIR,BACKUP_DIR): d.mkdir(parents=True, exist_ok=True)

def all_csvs(root: Path)->List[Path]:
    out=[]
    if not root.exists(): return out
    for p in root.rglob("*.csv"):
        if any(part.lower()=="archive" for part in p.parts): continue
        out.append(p)
    return sorted(out)

def list_inputs()->List[Path]: return all_csvs(TRAIN_DIR)+all_csvs(GAMES_DIR)

def backup_file(path: Path, dry_run: bool)->None:
    if not path.exists(): return
    stamp=datetime.now().strftime("%Y%m%d-%H%M%S")
    dst=BACKUP_DIR / f"{path.stem}.{stamp}{path.suffix}"
    log(f"Backup: {path.name} -> {dst.name}")
    if not dry_run: shutil.copy2(path, dst)

def move_to_archive(file_path: Path, dry_run: bool)->None:
    archive_dir=file_path.parent / "archive"; archive_dir.mkdir(exist_ok=True)
    dst=archive_dir / file_path.name
    log(f"Archive -> {dst.relative_to(BASE)}")
    if not dry_run:
        if dst.exists():
            stamp=datetime.now().strftime("%Y%m%d-%H%M%S")
            dst=archive_dir / f"{file_path.stem}.{stamp}{file_path.suffix}"
        shutil.move(str(file_path), str(dst))

def detect_new_or_changed(state: Dict[str,Dict], candidates: List[Path])->List[Tuple[Path,float,int,str]]:
    to_process=[]
    for p in candidates:
        rel=str(p.relative_to(BASE)); st=p.stat(); prev=state.get(rel)
        if prev and prev.get("mtime")==st.st_mtime and prev.get("size")==st.st_size: continue
        digest=sha1(p)
        if (not prev) or prev.get("sha1")!=digest:
            to_process.append((p, st.st_mtime, st.st_size, digest))
    return to_process

# ---------- Weekly builder (MODEL LOOK: styled with xlsxwriter) ----------

EXPECTED = {
    "player":        ["player", "name", "full name", "athlete"],
    "date":          ["session_date", "date"],
    "opponent":      ["opponent"],
    "hid":           ["high intensity distance","hid","high-intensity distance","highintensitydistance"],
    "sprints":       ["sprints","no of sprints","noofsprints"],
    "accels":        ["accelerations","accelerations count"],
    "decels":        ["decelerations","decelerations count"],
    "total_distance":["total distance","distance","total dist","totaldistance"],
    "max_speed_raw": ["top speed (raw)", "max speed", "topspeed", "maxspeed", "top_speed","max_speed"],
    "pb_ref":        ["top speed"],  # from reference merge
}

def _pick(df: pd.DataFrame, keys: List[str])->str|None:
    low = {str(c).lower():c for c in df.columns}
    for k in keys:
        if k in low: return low[k]
    for k in keys:
        for lc, orig in low.items():
            if k in lc: return orig
    return None

def _parse_date_series(s: pd.Series)->pd.Series:
    dt = pd.to_datetime(s, errors="coerce")
    if dt.isna().mean()>0.5:
        dt2 = pd.to_datetime(s, errors="coerce", dayfirst=True)
        dt = dt.fillna(dt2)
    return dt.dt.normalize()

def _daily_weekly_like_model(full: pd.DataFrame):
    c_player = _pick(full, EXPECTED["player"]);    assert c_player, "No player col"
    c_date   = _pick(full, EXPECTED["date"]);      assert c_date, "No date/session_date col"

    def numcol(key):
        c=_pick(full, EXPECTED[key])
        return pd.to_numeric(full[c], errors="coerce") if c else pd.Series(pd.NA, index=full.index)

    full2 = pd.DataFrame({
        "Player": full[c_player].astype(str).str.strip(),
        "date":   _parse_date_series(full[c_date]),
        "Opponent": full[_pick(full, EXPECTED["opponent"])] if _pick(full, EXPECTED["opponent"]) else "",
        "HID":    numcol("hid"),
        "Sprints":numcol("sprints"),
        "Accelerations": numcol("accels"),
        "Decelerations": numcol("decels"),
        "Total_Distance": numcol("total_distance"),
        "MaxSpeed": pd.to_numeric(full[_pick(full, EXPECTED["max_speed_raw"])] if _pick(full, EXPECTED["max_speed_raw"]) else pd.Series(pd.NA), errors="coerce"),
        "PB_Ref": pd.to_numeric(full[_pick(full, EXPECTED["pb_ref"])] if _pick(full, EXPECTED["pb_ref"]) else pd.Series(pd.NA), errors="coerce"),
    })
    full2 = full2.dropna(subset=["Player","date"])
    full2["player_key"] = full2["Player"].str.casefold()

    pb_by_ref  = full2.groupby("player_key")["PB_Ref"].max(min_count=1)
    pb_by_data = full2.groupby("player_key")["MaxSpeed"].max(min_count=1)
    pb = pd.DataFrame({"player_key": pb_by_ref.index})
    pb["PB_MaxSpeed"] = pb_by_ref.values
    pb["PB_MaxSpeed"].fillna(pb_by_data, inplace=True)

    daily = (
        full2.groupby(["player_key","Player","date"], dropna=False)
             .agg(HID=("HID","sum"), Sprints=("Sprints","sum"),
                  Accelerations=("Accelerations","sum"), Decelerations=("Decelerations","sum"),
                  Total_Distance=("Total_Distance","sum"), MaxSpeed=("MaxSpeed","max"),
                  Opponent=("Opponent","max"))
             .reset_index()
    )
    daily = daily.merge(pb, on="player_key", how="left")
    daily["%PB"] = (daily["MaxSpeed"] / daily["PB_MaxSpeed"] * 100).round(1)
    daily["Below90PB"] = daily["%PB"] < 90.0
    daily["WeekStart"] = (daily["date"] - pd.to_timedelta(daily["date"].dt.weekday, unit="D")).dt.normalize()
    daily["WeekEnd"]   = daily["WeekStart"] + pd.to_timedelta(6, unit="D")

    weekly = (
        daily.groupby(["player_key","Player","WeekStart"], dropna=False)
             .agg(HID=("HID","sum"), Sprints=("Sprints","sum"),
                  Accelerations=("Accelerations","sum"), Decelerations=("Decelerations","sum"),
                  Total_Distance=("Total_Distance","sum"),
                  MaxSpeed=("MaxSpeed","max"),
                  Days_Recorded=("date","nunique"),
                  **{"Avg_%PB":("%PB","mean"), "Best_%PB":("%PB","max")})
             .reset_index()
    )
    weekly["Avg_%PB"]=weekly["Avg_%PB"].round(1)
    weekly["Best_%PB"]=weekly["Best_%PB"].round(1)

    per_game = daily.loc[daily["Opponent"].astype(str).str.len()>0,
                         ["player_key","Player","date","Opponent","HID","Sprints","Accelerations","Decelerations",
                          "Total_Distance","MaxSpeed","PB_MaxSpeed","%PB","Below90PB","WeekStart"]].copy()

    return daily, weekly, per_game

def _weekly_session_counts(full_daily: pd.DataFrame, week_start: pd.Timestamp)->pd.DataFrame:
    wstart = pd.to_datetime(week_start).normalize()
    wend   = wstart + pd.to_timedelta(6, unit="D")
    wk = full_daily[(full_daily["date"]>=wstart)&(full_daily["date"]<=wend)].copy()
    if wk.empty:
        return pd.DataFrame(columns=["player_key","Player","Total sessions(Games and training)","Total training sessions","Total games"])
    wk["is_game"] = wk["Opponent"].astype(str).str.len()>0
    sess = wk.drop_duplicates(subset=["player_key","Player","date","Opponent"])
    totals = sess.groupby(["player_key","Player"], dropna=False).size().rename("Total sessions(Games and training)").reset_index()
    t_games = sess.loc[sess["is_game"]].groupby(["player_key","Player"], dropna=False).size().rename("Total games").reset_index()
    out = totals.merge(t_games, on=["player_key","Player"], how="left")
    out["Total games"] = out["Total games"].fillna(0).astype(int)
    out["Total training sessions"] = (out["Total sessions(Games and training)"] - out["Total games"]).astype(int)
    return out

def _dates_to_text(df: pd.DataFrame, cols=("date","WeekStart","WeekEnd"))->pd.DataFrame:
    out=df.copy()
    for c in cols:
        if c in out.columns:
            if pd.api.types.is_datetime64_any_dtype(out[c]):
                out[c]=out[c].dt.strftime("%m/%d/%y")
            else:
                parsed=pd.to_datetime(out[c], errors="coerce")
                mask=parsed.notna(); out.loc[mask,c]=parsed.loc[mask].dt.strftime("%m/%d/%y")
    return out

# ---- Styling helpers (xlsxwriter) ----
def _add_formats(book):
    fmt_header  = book.add_format({"bold": True, "bg_color": "#000000", "font_color": "#FFFFFF", "border": 1})
    fmt_alt     = book.add_format({"bg_color": "#FAFAFA"})
    fmt_one_dec = book.add_format({"num_format": "0.0"})
    fmt_date    = book.add_format({"num_format": "mm/dd/yy"})
    fmt_true    = book.add_format({"bg_color": "#C6EFCE"})  # green
    fmt_false   = book.add_format({"bg_color": "#FFF2CC"})  # yellow
    fmt_lowpb   = book.add_format({"bg_color": "#F8CBAD"})  # light red for %PB < 85
    return fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb

def _format_ws(ws, df, book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb):
    ws.set_row(0, None, fmt_header)
    ws.freeze_panes(1, 0)
    # autosize columns
    for cidx, col in enumerate(df.columns):
        vals = df[col].astype(str).head(200).tolist()
        base = max([len(str(col))] + [len(v) for v in vals]) + 2
        width = max(14, min(50, base))
        ws.set_column(cidx, cidx, width)
    # zebra rows
    for r in range(1, len(df) + 1):
        if r % 2 == 0:
            ws.set_row(r, None, fmt_alt)
    # %PB formatting + rules
    if "%PB" in df.columns:
        c = df.columns.get_loc("%PB")
        ws.conditional_format(1, c, len(df), c, {"type": "3_color_scale"})
        ws.set_column(c, c, None, fmt_one_dec)
        ws.conditional_format(1, c, len(df), c, {'type': 'cell', 'criteria': '<', 'value': 85, 'format': fmt_lowpb})
    # date columns formatting (if any slipped as numbers)
    for colname in ["date", "WeekStart", "WeekEnd"]:
        if colname in df.columns:
            c = df.columns.get_loc(colname)
            ws.set_column(c, c, None, fmt_date)
    # boolean highlight
    if "Below90PB" in df.columns:
        c = df.columns.get_loc("Below90PB")
        ws.conditional_format(1, c, len(df), c, {'type': 'cell', 'criteria': '==', 'value': True,  'format': fmt_true})
        ws.conditional_format(1, c, len(df), c, {'type': 'cell', 'criteria': '==', 'value': False, 'format': fmt_false})

def _apply_autofilter(ws, df):
    if df.empty: return
    last_row = len(df)
    last_col = len(df.columns) - 1
    ws.autofilter(0, 0, last_row, last_col)

def build_weeklies_like_model(all_wb: Path, dry_run: bool)->None:
    if not all_wb.exists():
        log("ALL workbook does not exist yet; skipping weekly build."); return
    try: ts = pd.read_excel(all_wb, sheet_name="Training Sessions")
    except Exception: ts = None
    try: gs = pd.read_excel(all_wb, sheet_name="Games")
    except Exception: gs = None
    if ts is None and gs is None:
        log("No rollup sheets found; skipping weekly build."); return

    frames=[]
    if ts is not None:
        if "session_date" in ts.columns:
            ts = ts.copy(); ts["__date"] = ts["session_date"]
        frames.append(ts)
    if gs is not None:
        if "session_date" in gs.columns:
            gtmp=gs.copy(); gtmp["__date"]=gtmp["session_date"]; frames.append(gtmp)
        else:
            frames.append(gs)

    full = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if full.empty:
        log("Nothing to export weekly."); return

    daily, weekly, per_game = _daily_weekly_like_model(full)

    week_keys = sorted(weekly["WeekStart"].dropna().unique())
    for wk in week_keys:
        out_path = REPORTS_DIR / f"Team_Report_{pd.to_datetime(wk).date()}.xlsx"
        log(f"Weekly report -> {out_path.name}")
        if dry_run: continue

        # filter to week
        wkey = pd.to_datetime(wk)
        daily_w  = daily.loc[daily["WeekStart"]==wkey].sort_values(["date","Player"]).copy()
        weekly_w = weekly.loc[weekly["WeekStart"]==wkey].sort_values(["Player"]).copy()
        per_game_w = per_game.loc[per_game["WeekStart"]==wkey].sort_values(["date","Opponent","Player"]).copy()

        # session counts
        counts = _weekly_session_counts(daily, wkey)
        weekly_w = weekly_w.merge(counts, on=["player_key","Player"], how="left")
        for c in ["Total sessions(Games and training)","Total training sessions","Total games"]:
            if c not in weekly_w.columns: weekly_w[c]=0
            weekly_w[c] = weekly_w[c].fillna(0).astype(int)

        # coach overview
        wstart = wkey.normalize()
        wend = wstart + pd.to_timedelta(6, unit="D")
        team_sessions = daily_w.drop_duplicates(subset=["date","Opponent"])
        n_games = (team_sessions["Opponent"].astype(str).str.len()>0).sum()
        n_all = len(team_sessions); n_training = n_all - n_games
        unique_players = daily_w["player_key"].nunique()
        avg_pb = round(daily_w["%PB"].mean(),1) if not daily_w.empty else float("nan")
        below90 = int(daily_w["Below90PB"].sum()) if not daily_w.empty else 0
        coach_df = pd.DataFrame([{
            "Week Start": wstart.date(), "Week End": wend.date(),
            "Total Sessions": int(n_all), "Training Sessions": int(n_training), "Games": int(n_games),
            "Unique Players": int(unique_players), "Avg %PB (player-days)": avg_pb,
            "Player-days <90%PB": below90
        }])

        # text-date conversion for outputs
        coach_out   = _dates_to_text(coach_df, cols=("WeekStart","WeekEnd"))
        daily_out   = _dates_to_text(daily_w).drop(columns=["player_key"], errors="ignore")
        weekly_out  = _dates_to_text(weekly_w, cols=("WeekStart",)).drop(columns=["player_key","Days_Recorded"], errors="ignore")
        per_game_out= _dates_to_text(per_game_w, cols=("date","WeekStart")).drop(columns=["player_key"], errors="ignore")

        # write with XLSXWRITER + styling
        with pd.ExcelWriter(out_path, engine="xlsxwriter") as xw:
            book = xw.book
            fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb = _add_formats(book)

            # Index with links
            index_df = pd.DataFrame({"Jump to:":["Daily_Report","Weekly_Report","Player_Summary"] + (["Per_Game_Report"] if not per_game_out.empty else [])})
            index_df.to_excel(xw, sheet_name="Index", index=False)
            idx_ws = xw.sheets["Index"]
            idx_ws.set_row(0, None, fmt_header)
            idx_ws.set_column(0, 0, 26)
            idx_ws.write_url(1, 0, "internal:'Daily_Report'!A1", string="Daily_Report")
            idx_ws.write_url(2, 0, "internal:'Weekly_Report'!A1", string="Weekly_Report")
            idx_ws.write_url(3, 0, "internal:'Player_Summary'!A1", string="Player_Summary")
            if not per_game_out.empty:
                idx_ws.write_url(4, 0, "internal:'Per_Game_Report'!A1", string="Per_Game_Report")

            # Coach_Overview
            coach_out.to_excel(xw, sheet_name="Coach_Overview", index=False)
            ws = xw.sheets["Coach_Overview"]; _format_ws(ws, coach_out, book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb); _apply_autofilter(ws, coach_out)

            # Daily_Report
            daily_out.to_excel(xw, sheet_name="Daily_Report", index=False)
            ws = xw.sheets["Daily_Report"]; _format_ws(ws, daily_out, book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb); _apply_autofilter(ws, daily_out)

            # Weekly_Report
            weekly_out.to_excel(xw, sheet_name="Weekly_Report", index=False)
            ws = xw.sheets["Weekly_Report"]; _format_ws(ws, weekly_out, book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb); _apply_autofilter(ws, weekly_out)

            # Per_Game_Report
            if not per_game_out.empty:
                per_game_out.to_excel(xw, sheet_name="Per_Game_Report", index=False)
                ws = xw.sheets["Per_Game_Report"]; _format_ws(ws, per_game_out, book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb); _apply_autofilter(ws, per_game_out)

            # Player_Summary (per-week from Daily)
            wk_ps = (
                daily_w.drop_duplicates(subset=["player_key","date"])
                       .groupby(["player_key","Player"], dropna=False)
                       .agg(PB_MaxSpeed=("PB_MaxSpeed","max"),
                            Best_Daily_MaxSpeed=("MaxSpeed","max"),
                            **{"Avg_Daily_%PB":("%PB","mean")},
                            Days_Recorded=("date","nunique"))
                       .reset_index()
            )
            wk_ps["Avg_Daily_%PB"]=wk_ps["Avg_Daily_%PB"].round(1)
            wk_ps = wk_ps.merge(counts, on=["player_key","Player"], how="left")
            for c in ["Total sessions(Games and training)","Total training sessions","Total games"]:
                if c not in wk_ps.columns: wk_ps[c]=0
                wk_ps[c]=wk_ps[c].fillna(0).astype(int)
            ps_out = wk_ps.drop(columns=["player_key","Days_Recorded"], errors="ignore").sort_values("Player")
            ps_out.to_excel(xw, sheet_name="Player_Summary", index=False)
            ws = xw.sheets["Player_Summary"]; _format_ws(ws, ps_out, book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb); _apply_autofilter(ws, ps_out)

            # -------- NEW: per-training-day tabs (Train_MM-DD) --------
            # A "training" day is any daily row with empty Opponent.
            train_only = daily_w.loc[daily_w["Opponent"].astype(str).str.len()==0].copy()
            if not train_only.empty:
                for d in sorted(train_only["date"].dt.normalize().unique()):
                    day_df = train_only.loc[train_only["date"].dt.normalize()==pd.to_datetime(d)] \
                                       .sort_values("Player").copy()
                    if day_df.empty: continue
                    sheet_name = f"Train_{pd.to_datetime(d).strftime('%m-%d')}"[:31]
                    i = 2
                    while sheet_name in xw.sheets:
                        sheet_name = f"Train_{pd.to_datetime(d).strftime('%m-%d')}_{i}"[:31]
                        i += 1
                    day_out = _dates_to_text(day_df).drop(columns=["player_key"], errors="ignore")
                    day_out.to_excel(xw, sheet_name=sheet_name, index=False)
                    ws = xw.sheets[sheet_name]
                    _format_ws(ws, day_out, book, fmt_header, fmt_alt, fmt_one_dec, fmt_date, fmt_true, fmt_false, fmt_lowpb)
                    _apply_autofilter(ws, day_out)

# -------------------- main --------------------
def main(argv: List[str])->int:
    parser=argparse.ArgumentParser(description="Incremental soccer data processor")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions (no writes, no moves)")
    args=parser.parse_args(argv)

    ensure_dirs()
    state=load_state()
    candidates=list_inputs()
    pending=detect_new_or_changed(state, candidates)

    if not pending:
        log("No new or changed files. ✨")
        build_weeklies_like_model(ALL_WB, args.dry_run)
        return 0

    log("Files to process:")
    for p,*_ in pending: log(f"  • {p.relative_to(BASE)}")

    processed_ok=[]
    backup_file(ALL_WB, args.dry_run)

    for p,mtime,size,digest in pending:
        rel=str(p.relative_to(BASE))
        try:
            if p.parent.samefile(TRAIN_DIR):
                if not TRAINING_FILENAME_RE.match(p.name):
                    raise ValueError(f"Training filename must be MM_DD_Training.csv (or with trailing _) → {p.name}")
                validate_and_process_training_csv(p, args.dry_run)
            elif p.parent.samefile(GAMES_DIR):
                if not GAME_FILENAME_RE.match(p.name):
                    raise ValueError(f"Game filename must be v_Opponent.csv → {p.name}")
                validate_and_process_game_csv(p, args.dry_run)
            else:
                log(f"Skipping unknown folder: {p}"); continue
            processed_ok.append((rel,mtime,size,digest))
            move_to_archive(p, args.dry_run)
        except Exception as e:
            log(f"ERROR processing {rel}: {e}")

    for rel,mtime,size,digest in processed_ok:
        state[rel]={"mtime":mtime,"size":size,"sha1":digest,"processed_at":time.time()}
    if processed_ok and not args.dry_run: save_state(state)

    log(f"Done. Updated {len(processed_ok)} file(s).")
    build_weeklies_like_model(ALL_WB, args.dry_run)
    return 0

if __name__=="__main__":
    raise SystemExit(main(sys.argv[1:]))
