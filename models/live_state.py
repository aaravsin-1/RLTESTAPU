"""
models/live_state.py
Per-match ephemeral player state.

Changes:
- boost_efficiency now uses average boost level (reliable on all API fields)
- All metric formulas are mode-aware via config.mode_cfg()
- Halftime snapshot for momentum detection
- aggression_trend property (last 60s vs full match)
- momentum property (2nd half vs 1st half aggression)
"""
from __future__ import annotations
import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class LiveEvent:
    kind:      str
    timestamp: float
    meta:      dict = field(default_factory=dict)


@dataclass
class LivePlayerState:
    primary_id: str
    name:       str
    team_num:   int

    # ── Match counters ────────────────────────────────────────────
    touches:  int = 0
    shots:    int = 0
    goals:    int = 0
    saves:    int = 0
    demos:    int = 0
    assists:  int = 0
    score:    int = 0

    # ── Spectator fields ──────────────────────────────────────────
    speed:         float = 0.0
    boost:         int   = 100
    is_boosting:   bool  = False
    is_supersonic: bool  = False
    on_ground:     bool  = True
    on_wall:       bool  = False
    demolished:    bool  = False

    # ── Boost: average level tracking (reliable across all modes) ─
    boost_sum:   float = 0.0
    tick_count:  int   = 0

    # ── Timing ───────────────────────────────────────────────────
    match_start_time: float = field(default_factory=time.time)

    # ── Events ───────────────────────────────────────────────────
    recent_events: deque = field(default_factory=lambda: deque(maxlen=500))

    # ── Halftime snapshot (for momentum detection) ────────────────
    ht_touches: int  = -1   # -1 = not yet recorded
    ht_goals:   int  = 0
    ht_shots:   int  = 0
    ht_demos:   int  = 0
    ht_saves:   int  = 0

    # ─────────────────────────────────────────────────────────────
    def elapsed_minutes(self) -> float:
        return max((time.time() - self.match_start_time) / 60.0, 1/60)

    def add_event(self, kind: str, meta: dict = None):
        self.recent_events.append(LiveEvent(kind, time.time(), meta or {}))

    def recent_window(self, secs: float) -> list[LiveEvent]:
        cutoff = time.time() - secs
        return [e for e in self.recent_events if e.timestamp >= cutoff]

    def record_halftime(self):
        """Called when match clock crosses 150s remaining."""
        self.ht_touches = self.touches
        self.ht_goals   = self.goals
        self.ht_shots   = self.shots
        self.ht_demos   = self.demos
        self.ht_saves   = self.saves

    def update_from_api(self, p: dict):
        self.touches  = p.get("Touches",  self.touches)
        self.shots    = p.get("Shots",    self.shots)
        self.goals    = p.get("Goals",    self.goals)
        self.saves    = p.get("Saves",    self.saves)
        self.demos    = p.get("Demos",    self.demos)
        self.assists  = p.get("Assists",  self.assists)
        self.score    = p.get("Score",    self.score)
        self.name     = p.get("Name",     self.name)

        self.speed         = p.get("Speed",       self.speed)
        self.boost         = p.get("Boost",       self.boost)
        self.is_boosting   = p.get("bBoosting",   self.is_boosting)
        self.is_supersonic = p.get("bSupersonic", self.is_supersonic)
        self.on_ground     = p.get("bOnGround",   self.on_ground)
        self.on_wall       = p.get("bOnWall",     self.on_wall)
        self.demolished    = p.get("bDemolished", self.demolished)

        # Accumulate boost for average (works regardless of SPECTATOR status)
        self.boost_sum  += self.boost
        self.tick_count += 1

    # ── Mode config ───────────────────────────────────────────────
    @staticmethod
    def _mc() -> dict:
        from config import mode_cfg
        return mode_cfg()

    # ── Core metrics ─────────────────────────────────────────────
    @property
    def boost_efficiency(self) -> float:
        """
        Average boost level as a fraction (0-1).
        High avg = conserving and collecting pads well.
        Low avg = burning constantly / boost-starved.
        Reliable on all API modes — does not depend on SPECTATOR fields.
        """
        if self.tick_count == 0:
            return 0.5
        return (self.boost_sum / self.tick_count) / 100.0

    @property
    def shot_accuracy(self) -> float:
        return self.goals / self.shots if self.shots > 0 else 0.0

    @property
    def aggression_score(self) -> float:
        """
        Calibrated per game mode via MODE_CONFIGS.
        1v1 norms are higher (you touch every ball).
        3v3 norms are lower (split across 3 players).
        """
        mc = self._mc()
        m  = self.elapsed_minutes()
        t  = min(self.touches / m / mc["touch_norm"], 1.0) * 0.40
        s  = min(self.shots   / m / mc["shot_norm"],  1.0) * 0.40
        d  = min(self.demos   / m / mc["demo_norm"],  1.0) * 0.20
        return min(t + s + d, 1.0)

    @property
    def efficiency_score(self) -> float:
        """Value produced per touch, normalised per game mode."""
        if self.touches == 0:
            return 0.0
        mc  = self._mc()
        val = (
            self.goals   * 3.0 +
            self.shots   * 0.5 +
            self.assists * 2.0 +
            self.saves   * 2.0
        ) / self.touches
        return min(val / mc["eff_normalizer"], 1.0)

    @property
    def risk_score(self) -> float:
        mc     = self._mc()
        m      = self.elapsed_minutes()
        demo_r = min(self.demos / m / mc["demo_norm"], 1.0)
        miss_r = (1 - self.shot_accuracy) if self.shots > 0 else 0.5
        return demo_r * 0.70 + miss_r * 0.30

    # ── Trend (last 60s vs full match) ────────────────────────────
    @property
    def aggression_trend(self) -> str:
        """
        '↑' if significantly more aggressive in last 60s than full match.
        '↓' if significantly less. '' if stable or insufficient data.
        """
        from config import TREND_WINDOW_SECS, TREND_THRESHOLD
        if self.elapsed_minutes() < 1.5:
            return ""   # not enough match history to compare against

        recent  = self.recent_window(TREND_WINDOW_SECS)
        touches = sum(1 for e in recent if e.kind == "BallHit")
        demos   = sum(1 for e in recent if "Demo" in e.kind)

        mc = self._mc()
        w  = TREND_WINDOW_SECS / 60.0
        recent_agg = min(
            touches / w / mc["touch_norm"] * 0.50 +
            demos   / w / mc["demo_norm"]  * 0.50,
            1.0
        )
        diff = recent_agg - self.aggression_score
        if diff >  TREND_THRESHOLD: return "↑"
        if diff < -TREND_THRESHOLD: return "↓"
        return ""

    # ── Momentum (2nd half vs 1st half) ──────────────────────────
    @property
    def momentum(self) -> str:
        """
        'pressing'  — significantly more aggressive in 2nd half
        'fading'    — significantly less aggressive in 2nd half
        'stable'    — no significant change
        'unknown'   — halftime not yet reached
        """
        from config import MOMENTUM_THRESHOLD
        if self.ht_touches < 0:
            return "unknown"

        mc = self._mc()
        m  = 2.5  # approximate minutes per half

        ht = self.ht_touches
        hd = self.ht_demos
        h1_agg = min(
            ht / m / mc["touch_norm"] * 0.60 +
            hd / m / mc["demo_norm"]  * 0.40,
            1.0
        )

        st = max(self.touches - self.ht_touches, 0)
        sd = max(self.demos   - self.ht_demos,   0)
        h2_agg = min(
            st / m / mc["touch_norm"] * 0.60 +
            sd / m / mc["demo_norm"]  * 0.40,
            1.0
        )

        diff = h2_agg - h1_agg
        if diff >  MOMENTUM_THRESHOLD: return "pressing"
        if diff < -MOMENTUM_THRESHOLD: return "fading"
        return "stable"
