import pandas as pd

# === INPUT FILES ===
TRAINING_PATH = "Training Sessions STATSport.xlsx"
GAMES_PATH = "Games Fall25 STATSport.xlsx"
OUT_XLSX = "Training_vs_Game_MaxSpeed_Comparison.xlsx"

# === HELPERS ===
def clean_cols(df):
    df = df.copy()
    df.columns = (
        df.columns.astype(str)
        .str.strip()
        .str.lower()
        .str.replace("\n", " ", regex=False)
        .str.replace(r"\s+", " ", regex=True)
        .str.replace(" ", "_")
    )
    return df

def detect_col(df, candidates):
    cols = list(df.columns)
    for cand in candidates:
        if cand in cols:
            return cand
    for c in cols:
        for cand in candidates:
            if cand in c:
                return c
    return None

def try_numeric(s):
    return pd.to_numeric(s, errors="coerce")

# === LOAD TRAINING (all sheets) ===
train_xl = pd.ExcelFile(TRAINING_PATH)
train_frames = []
for sh in train_xl.sheet_names:
    df = train_xl.parse(sh, dtype=object)
    df = clean_cols(df).dropna(how="all")
    if df.shape[1] == 0:
        continue
    df["session"] = sh
    train_frames.append(df)
training = pd.concat(train_frames, ignore_index=True, sort=False)

player_cols = ["player", "name", "athlete", "player_name", "full_name"]
max_speed_cols = ["max_speed", "maxspeed", "top_speed", "maximum_speed"]

pcol_t = detect_col(training, player_cols)
mcol_t = detect_col(training, max_speed_cols)
training = training.dropna(subset=[pcol_t]).copy()
training["player_key"] = training[pcol_t].astype(str).str.strip().str.casefold()
training["max_speed_kmh"] = try_numeric(training[mcol_t])

train_pb = (
    training.groupby("player_key", dropna=False)
    .agg(player_display=(pcol_t, "first"),
         training_pb_kmh=("max_speed_kmh", "max"))
    .reset_index()
)

# === LOAD GAMES (all opponent sheets) ===
games_xl = pd.ExcelFile(GAMES_PATH)
game_frames = []
for sh in games_xl.sheet_names:
    df = games_xl.parse(sh, dtype=object)
    df = clean_cols(df).dropna(how="all")
    if df.shape[1] == 0:
        continue
    df["opponent"] = sh.strip()
    game_frames.append(df)
games = pd.concat(game_frames, ignore_index=True, sort=False)

pcol_g = detect_col(games, player_cols)
mcol_g = detect_col(games, max_speed_cols)
games = games.dropna(subset=[pcol_g]).copy()
games["player_key"] = games[pcol_g].astype(str).str.strip().str.casefold()
games["game_max_kmh"] = try_numeric(games[mcol_g])

games_long = games[["player_key", pcol_g, "opponent", "game_max_kmh"]].rename(
    columns={pcol_g: "player_display"}
)

# === COMPARE TRAINING PB vs GAME ===
cmp_long = games_long.merge(train_pb[["player_key", "training_pb_kmh"]], on="player_key", how="left")
cmp_long["pct_of_pb"] = (cmp_long["game_max_kmh"] / cmp_long["training_pb_kmh"]).round(3)
cmp_long["delta_kmh"] = (cmp_long["game_max_kmh"] - cmp_long["training_pb_kmh"]).round(2)
cmp_long["flag_<90%PB"] = cmp_long["pct_of_pb"] < 0.90

# Per-player summary
player_summary = (
    cmp_long.groupby(["player_key", "player_display"], dropna=False)
    .agg(training_pb_kmh=("training_pb_kmh", "max"),
         best_game_kmh=("game_max_kmh", "max"),
         avg_game_kmh=("game_max_kmh", "mean"),
         best_game_pct_of_pb=("pct_of_pb", "max"),
         games_count=("opponent", "nunique"))
    .reset_index()
)

# Wide pivot (player × opponent)
wide_pct = (
    cmp_long.pivot_table(index="player_display",
                         columns="opponent",
                         values="pct_of_pb",
                         aggfunc="max")
    .round(3)
    .reset_index()
)

# Flags
flags = cmp_long.loc[cmp_long["flag_<90%PB"], 
    ["player_display", "opponent", "game_max_kmh", "training_pb_kmh", "pct_of_pb", "delta_kmh"]
]

# === EXPORT TO EXCEL ===
with pd.ExcelWriter(OUT_XLSX, engine="xlsxwriter") as xw:
    train_pb.to_excel(xw, sheet_name="Training_PB", index=False)
    games_long.to_excel(xw, sheet_name="Games_Long", index=False)
    cmp_long.to_excel(xw, sheet_name="Compare_Long", index=False)
    player_summary.to_excel(xw, sheet_name="Player_Summary", index=False)
    wide_pct.to_excel(xw, sheet_name="Compare_Wide_%PB", index=False)
    flags.to_excel(xw, sheet_name="Flags_<90%PB", index=False)

print(f"Done! File saved as {OUT_XLSX}")
