"""
storage/self_db.py

Fixes:
- ensure_session() is now called in __init__ (was defined but never called)
- Session resets on new calendar day, not just after 4-hour gap
- session_streak (today's streak) tracked separately from all-time streak
- current_streak is persistent (carry over win streaks between days is correct)
- Fatigue detection: both eff AND agg dropping
"""
from __future__ import annotations
import json, os, logging, time, datetime
from models.self_profile import SelfProfile
from models.session_record import MatchRecord
from config import (
    SELF_DB_PATH, MATCH_HISTORY_PATH, EMA_ALPHA,
    SESSION_WINDOW_HOURS, TILT_EFF_DROP, TILT_WINDOW,
    FATIGUE_EFF_DROP, FATIGUE_AGG_DROP, MAX_MATCH_HISTORY
)

log = logging.getLogger(__name__)


class SelfDB:
    def __init__(self):
        self.profile = SelfProfile()
        self.history: list[MatchRecord] = []
        self._load()
        # FIX: call ensure_session on startup so TODAY record is correct
        self.ensure_session()

    # ── Persistence ───────────────────────────────────────────────
    def _load(self):
        if os.path.exists(SELF_DB_PATH):
            try:
                with open(SELF_DB_PATH) as f:
                    self.profile = SelfProfile.from_dict(json.load(f))
                log.info(f"Self profile: {self.profile.total_matches} matches, "
                         f"streak={self.profile.streak_label}")
            except Exception as e:
                log.error(f"SelfDB load: {e}")

        if os.path.exists(MATCH_HISTORY_PATH):
            try:
                with open(MATCH_HISTORY_PATH) as f:
                    self.history = [MatchRecord.from_dict(d) for d in json.load(f)]
                log.info(f"History: {len(self.history)} records.")
            except Exception as e:
                log.error(f"History load: {e}")

    def _save(self):
        os.makedirs("data", exist_ok=True)
        try:
            with open(SELF_DB_PATH, "w") as f:
                json.dump(self.profile.to_dict(), f, indent=2)
            with open(MATCH_HISTORY_PATH, "w") as f:
                json.dump(
                    [r.to_dict() for r in self.history[-MAX_MATCH_HISTORY:]], f, indent=2
                )
        except Exception as e:
            log.error(f"SelfDB save: {e}")

    # ── Session management ────────────────────────────────────────
    def ensure_session(self):
        """
        Reset today's session counters if it's a new calendar day.
        Uses date comparison so the reset happens at midnight,
        not just after a 4-hour gap.

        current_streak is NOT reset — carrying a win/loss streak
        across days is correct and meaningful (like a ranked ladder).
        """
        p = self.profile
        now      = time.time()
        today    = datetime.date.today()

        # Determine the date of the last match (or session start)
        last_ts = self.history[-1].timestamp if self.history else p.session_start
        last_date = datetime.date.fromtimestamp(last_ts)

        if last_date < today:
            log.info(
                f"New day detected ({last_date} → {today}). "
                f"Resetting session. Streak ({p.streak_label}) carries over."
            )
            p.session_matches  = 0
            p.session_wins     = 0
            p.session_streak   = 0   # today's streak resets
            p.session_start    = now
            self._save()
        elif p.session_start == 0:
            # First ever run
            p.session_start = now

    # ── Commit ────────────────────────────────────────────────────
    def commit_match(self, record: MatchRecord):
        # Ensure session is fresh before recording
        self.ensure_session()

        p = self.profile
        a = EMA_ALPHA
        n = p.total_matches

        def ema(old, new):     return (1 - a) * old + a * new
        def run_avg(old, new): return float(new) if n == 0 else (old * n + new) / (n + 1)

        # EMA for behavioural metrics
        p.avg_aggression    = ema(p.avg_aggression,    record.aggression)
        p.avg_efficiency    = ema(p.avg_efficiency,    record.efficiency)
        p.avg_risk          = ema(p.avg_risk,          record.risk)
        p.avg_boost_eff     = ema(p.avg_boost_eff,     record.boost_eff)
        p.avg_shot_accuracy = ema(p.avg_shot_accuracy, record.shot_accuracy)

        # Running average for counting stats
        p.avg_goals   = run_avg(p.avg_goals,   record.goals)
        p.avg_saves   = run_avg(p.avg_saves,   record.saves)
        p.avg_touches = run_avg(p.avg_touches, record.touches)
        p.avg_score   = run_avg(p.avg_score,   record.score)

        # Win/loss counters
        p.total_matches   += 1
        p.session_matches += 1

        if record.won:
            p.total_wins    += 1
            p.session_wins  += 1
            # All-time streak (carries across days)
            p.current_streak  = max(p.current_streak, 0) + 1
            p.best_win_streak = max(p.best_win_streak, p.current_streak)
            # Today's streak
            p.session_streak  = max(p.session_streak, 0) + 1
        else:
            p.total_losses  += 1
            # All-time streak
            p.current_streak = min(p.current_streak, 0) - 1
            p.worst_loss_streak = max(p.worst_loss_streak, abs(p.current_streak))
            # Today's streak
            p.session_streak = min(p.session_streak, 0) - 1

        p.last_seen = time.time()
        self.history.append(record)
        self._save()

        log.info(
            f"Match committed: {'WIN' if record.won else 'LOSS'} | "
            f"streak={p.streak_label} session_streak={p.session_streak} | "
            f"today={p.session_wins}W-{p.session_matches - p.session_wins}L"
        )

    # ── Queries ───────────────────────────────────────────────────
    def recent(self, n: int = 10) -> list[MatchRecord]:
        return self.history[-n:]

    def session_records(self) -> list[MatchRecord]:
        """All matches from the current calendar day."""
        today  = datetime.date.today()
        return [
            r for r in self.history
            if datetime.date.fromtimestamp(r.timestamp) == today
        ]

    def last_match(self) -> MatchRecord | None:
        return self.history[-1] if self.history else None

    def tilt_detected(self) -> bool:
        """Efficiency-only drop over last N matches — frustration pattern."""
        recent = self.recent(TILT_WINDOW)
        if len(recent) < TILT_WINDOW:
            return False
        return (recent[0].efficiency - recent[-1].efficiency) > TILT_EFF_DROP

    def fatigue_detected(self) -> bool:
        """Both efficiency AND aggression dropping — tiredness pattern."""
        recent = self.recent(4)
        if len(recent) < 4:
            return False
        old_eff = sum(r.efficiency for r in recent[:2]) / 2
        new_eff = sum(r.efficiency for r in recent[2:]) / 2
        old_agg = sum(r.aggression for r in recent[:2]) / 2
        new_agg = sum(r.aggression for r in recent[2:]) / 2
        return (
            (old_eff - new_eff) > FATIGUE_EFF_DROP and
            (old_agg - new_agg) > FATIGUE_AGG_DROP
        )
