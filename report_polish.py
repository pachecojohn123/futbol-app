
"""
report_polish.py — drop-in "polish layer" for your soccer analytics pipeline.

USAGE (in your existing script, AFTER you've built your page DataFrames):
-----------------------------------------------------------------------
from report_polish import write_styled_report, standardize_and_format

# Suppose you already computed the per-page DataFrames:
# df_pages = {"compare_wide_%PB": df_compare, "flags_<90%PB": df_flags, ...}
df_pages = standardize_and_format(df_pages)  # optional: unify names/round/percents
output_path = write_styled_report(df_pages, "Soccer_Analytics_Report.xlsx")
print("Wrote:", output_path)

This module will:
- Standardize common column names and ordering (Player, Team, Position, Minutes, %PB, Pass %, xG, xA).
- Round and percent-format key metrics.
- Export a clean multi-sheet Excel file with:
    * Frozen headers
    * Auto column widths
    * Header styling + zebra striping
    * 3-color heatmaps for key stats
    * A Summary sheet with KPIs and a Top 10 %PB bar chart
"""

from __future__ import annotations
import pandas as pd
from pandas.api.types import is_numeric_dtype
from typing import Dict, List, Tuple, Iterable, Optional, Any
from pathlib import Path

# --------------------------- Config ---------------------------------

COL_RENAMES = {
    "player_name": "Player",
    "player": "Player",
    "minutes": "Minutes",
    "min": "Minutes",
    "pos": "Position",
    "position": "Position",
    "team": "Team",
    "%pb": "%PB",
    "pb%": "%PB",
    "pass_accuracy": "Pass %",
    "pass%": "Pass %",
    "xg": "xG",
    "xa": "xA",
}

COL_ORDER = ["Player", "Team", "Position", "Minutes", "%PB", "Pass %", "xG", "xA"]
PERCENT_COLS = {"%PB", "Pass %"}
ROUND_MAP = {"xG": 2, "xA": 2, "%PB": 1, "Pass %": 1}

# ------------------------ Helpers -----------------------------------

def _rename_like_config(df: pd.DataFrame) -> pd.DataFrame:
    new_cols = {}
    for c in df.columns:
        key = str(c).strip().lower()
        new_cols[c] = COL_RENAMES.get(key, c)
    return df.rename(columns=new_cols)

def _reorder(df: pd.DataFrame) -> pd.DataFrame:
    front = [c for c in COL_ORDER if c in df.columns]
    rest = [c for c in df.columns if c not in front]
    return df[front + rest]

def _round_and_scale_percents(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    # round numerics
    for col, ndp in ROUND_MAP.items():
        if col in out.columns and is_numeric_dtype(out[col]):
            out[col] = out[col].round(ndp)
    # scale percent-like columns to 0..100 if they look like 0..1
    for col in PERCENT_COLS:
        if col in out.columns and is_numeric_dtype(out[col]):
            series = out[col]
            # if most values <=1, treat as 0..1 and convert to 0..100
            non_na = series.dropna()
            if len(non_na) and (non_na <= 1).mean() > 0.7:
                out[col] = (series * 100).round(1)
    return out

def standardize_columns(df: pd.DataFrame) -> pd.DataFrame:
    return _reorder(_rename_like_config(df))

def standardize_and_format(df_pages: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    out = {}
    for k, df in df_pages.items():
        tmp = standardize_columns(df)
        tmp = _round_and_scale_percents(tmp)
        out[k] = tmp
    return out

# --------------------- Excel Writer ---------------------------------

def _auto_width(ws, df: pd.DataFrame):
    for idx, col in enumerate(df.columns):
        # base width on max string length in the column or header
        items = df[col].astype(str).tolist() + [str(col)]
        max_len = max((len(x) for x in items if x is not None), default=10)
        ws.set_column(idx, idx, min(max_len + 2, 42))

def _apply_number_formats(ws, df: pd.DataFrame, workbook):
    fmt_int = workbook.add_format({"num_format": "0"})
    fmt_1d  = workbook.add_format({"num_format": "0.0"})
    fmt_2d  = workbook.add_format({"num_format": "0.00"})
    fmt_pct = workbook.add_format({"num_format": "0.0%"})
    for ci, col in enumerate(df.columns):
        if col in {"Minutes"}:
            ws.set_column(ci, ci, None, fmt_int)
        elif col in {"xG", "xA"}:
            ws.set_column(ci, ci, None, fmt_2d)
        elif col in PERCENT_COLS:
            ws.set_column(ci, ci, None, fmt_pct)
        else:
            # leave default
            pass

def write_styled_report(df_pages: Dict[str, pd.DataFrame], output_path: str | Path) -> str:
    """
    Writes a multi-sheet Excel with styles and a Summary sheet.
    Expects percent columns in 0..100 range in df_pages; we convert to 0..1 for Excel display.
    """
    output_path = Path(output_path)

    # Prepare copies with percent columns divided by 100 for proper Excel % formatting
    pages_for_excel = {}
    for name, df in df_pages.items():
        df2 = df.copy()
        for col in PERCENT_COLS:
            if col in df2.columns and is_numeric_dtype(df2[col]):
                df2[col] = df2[col] / 100.0
        pages_for_excel[name] = df2

    with pd.ExcelWriter(output_path, engine="xlsxwriter") as writer:
        wb = writer.book
        fmt_header = wb.add_format({"bold": True, "bg_color": "#EFEFEF", "border": 1})
        fmt_altrow = wb.add_format({"bg_color": "#FAFAFA"})
        fmt_title  = wb.add_format({"bold": True, "font_size": 14})
        fmt_kpi_key   = wb.add_format({"bold": True, "font_color": "#666666"})
        fmt_kpi_value = wb.add_format({"bold": True, "font_size": 12})
        fmt_pct = wb.add_format({"num_format": "0.0%"})

        # Summary values (best-effort from first page that has Minutes)
        summary_vals = {}
        for _, df in df_pages.items():
            if "Minutes" in df.columns:
                summary_vals["Players"] = df["Player"].nunique() if "Player" in df.columns else len(df)
                summary_vals["Total Minutes"] = int(df["Minutes"].sum())
                if "%PB" in df.columns and is_numeric_dtype(df["%PB"]):
                    summary_vals["Avg %PB"] = float(df["%PB"].mean())
                break

        # Write each page
        for sheet_name, df in pages_for_excel.items():
            safe_name = sheet_name[:31] or "Sheet"
            df.to_excel(writer, sheet_name=safe_name, index=False)
            ws = writer.sheets[safe_name]

            # freeze header
            ws.freeze_panes(1, 0)
            # header styling
            ws.set_row(0, None, fmt_header)
            # auto width
            _auto_width(ws, df)
            # zebra striping
            for r in range(1, len(df) + 1):
                if r % 2 == 0:
                    ws.set_row(r, None, fmt_altrow)
            # number formats
            _apply_number_formats(ws, df, wb)
            # heatmaps for key metrics
            heat_cols = [c for c in ["%PB", "Pass %", "xG", "xA"] if c in df.columns]
            for c in heat_cols:
                col_idx = df.columns.get_loc(c)
                ws.conditional_format(1, col_idx, len(df), col_idx, {"type": "3_color_scale"})

        # Summary sheet
        ws_sum = wb.add_worksheet("Summary")
        ws_sum.write(0, 0, "Match Analytics Summary", fmt_title)
        r = 2
        for k, v in summary_vals.items():
            ws_sum.write(r, 0, k, fmt_kpi_key)
            if k == "Avg %PB" and isinstance(v, (int, float)):
                ws_sum.write_number(r, 1, v/100.0, fmt_pct)  # display as percent
            else:
                ws_sum.write(r, 1, v, fmt_kpi_value)
            r += 1

        # Optional: small Top 10 %PB chart from the first page that has Player & %PB
        for name, df in df_pages.items():
            if "Player" in df.columns and "%PB" in df.columns and len(df) > 0:
                tmp = df.sort_values("%PB", ascending=False).head(10)[["Player", "%PB"]].copy()
                # Write a helper table to Summary (unscaled values)
                ws_sum.write(r+1, 0, "Player")
                ws_sum.write(r+1, 1, "%PB")
                for i, (_, row) in enumerate(tmp.iterrows(), start=0):
                    ws_sum.write(r+2+i, 0, str(row["Player"]))
                    ws_sum.write_number(r+2+i, 1, float(row["%PB"])/100.0, fmt_pct)

                chart = wb.add_chart({"type": "column"})
                # categories: players
                chart.add_series({
                    "name": "%PB",
                    "categories": ["Summary", r+2, 0, r+1+len(tmp)+1, 0],
                    "values":    ["Summary", r+2, 1, r+1+len(tmp)+1, 1],
                })
                chart.set_title({"name": "Top 10 %PB"})
                chart.set_legend({"position": "none"})
                ws_sum.insert_chart(r+1, 3, chart)
                break

    return str(output_path)
