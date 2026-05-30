# ================================================================
#  RL COACH — Configuration
# ================================================================

# ── Your identity ────────────────────────────────────────────────
LOCAL_PLAYER_NAME = "dogmiv"
GAME_MODE         = "2v2"      # "1v1" | "2v2" | "3v3"

# ── Mode-specific benchmarks ─────────────────────────────────────
# Each mode has different touch/shot rates and playstyle thresholds.
# 1v1: you touch every ball. 3v3: split across 3 players.
MODE_CONFIGS = {
    "1v1": {
        "touch_norm":    15.0,   # touches/min at max aggression
        "shot_norm":      2.5,   # shots/min at max aggression
        "demo_norm":      0.6,   # demos/min at max
        "eff_normalizer": 0.90,  # value/touch for exceptional player
        "agg_high":       0.80,
        "agg_low":        0.40,
        "label":         "1v1",
    },
    "2v2": {
        "touch_norm":     8.0,
        "shot_norm":      1.5,
        "demo_norm":      0.4,
        "eff_normalizer": 0.70,
        "agg_high":       0.65,
        "agg_low":        0.30,
        "label":         "2v2",
    },
    "3v3": {
        "touch_norm":     5.0,
        "shot_norm":      1.0,
        "demo_norm":      0.3,
        "eff_normalizer": 0.55,
        "agg_high":       0.55,
        "agg_low":        0.25,
        "label":         "3v3",
    },
}

def mode_cfg() -> dict:
    return MODE_CONFIGS.get(GAME_MODE, MODE_CONFIGS["2v2"])

# ── Rocket League Stats API ──────────────────────────────────────
RL_WS_HOST = "127.0.0.1"
RL_WS_PORT = 49123

# ── Overlay ──────────────────────────────────────────────────────
DASHBOARD_HOST = "0.0.0.0"
DASHBOARD_PORT = 5000
UI_SCALE       = 1.4   # 1.5 recommended for 1440p, 1.8 for 4K

# ── Storage ──────────────────────────────────────────────────────
PLAYER_DB_PATH     = "data/players.json"
SELF_DB_PATH       = "data/self_profile.json"
MATCH_HISTORY_PATH = "data/match_history.json"

# ── Profile learning ─────────────────────────────────────────────
EMA_ALPHA         = 0.25
MAX_MATCH_HISTORY = 100

# ── Session ──────────────────────────────────────────────────────
SESSION_WINDOW_HOURS = 4

# ── Confidence thresholds ─────────────────────────────────────────
CONFIDENCE_LOW  = 1
CONFIDENCE_MED  = 5
CONFIDENCE_HIGH = 12

# ── Tilt / fatigue detection ─────────────────────────────────────
TILT_EFF_DROP    = 0.15   # efficiency drop over TILT_WINDOW matches
TILT_WINDOW      = 3
FATIGUE_EFF_DROP = 0.10   # both eff AND agg must drop this much
FATIGUE_AGG_DROP = 0.10

# ── Momentum detection ───────────────────────────────────────────
MOMENTUM_THRESHOLD = 0.15   # diff between 2nd half and 1st half agg

# ── Trend arrows ─────────────────────────────────────────────────
TREND_WINDOW_SECS  = 60.0   # seconds to use for "recent" window
TREND_THRESHOLD    = 0.20   # change needed to show arrow

# ── Decision audit ───────────────────────────────────────────────
AUDIT_WINDOW_SECS = 12.0
