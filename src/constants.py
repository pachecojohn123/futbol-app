from typing import List

DATE_COL = "date"
PLAYER_ID = "player_id"
PLAYER_NAME = "player_name"
SESSION_ID = "session_id"
SESSION_TYPE = "session_type"
TEAM_COL = "team"
POSITION_COL = "position"
OPPONENT_COL = "opponent"
RESULT_COL = "match_result"

CORE_NUM_COLS: List[str] = [
    "minutes","distance_m","high_speed_distance_m","sprints",
    "accelerations","decelerations","max_speed_kmh","acute_load",
    "chronic_load","ratio_acwr","rpe","heart_rate_avg","heart_rate_max",
]

WELLNESS_COLS: List[str] = [
    "wellness_sleep","wellness_soreness","availability_status",
]
