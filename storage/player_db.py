from __future__ import annotations
import json, os, logging, time
from models.player_profile import PlayerProfile
from models.live_state import LivePlayerState
from config import PLAYER_DB_PATH, EMA_ALPHA

log = logging.getLogger(__name__)


class PlayerDB:
    def __init__(self):
        self._db: dict[str, PlayerProfile] = {}
        self._load()

    def _load(self):
        if not os.path.exists(PLAYER_DB_PATH): return
        try:
            with open(PLAYER_DB_PATH) as f:
                raw = json.load(f)
            for pid, d in raw.items():
                self._db[pid] = PlayerProfile.from_dict(d)
            log.info(f"Loaded {len(self._db)} opponent profiles.")
        except Exception as e:
            log.error(f"PlayerDB load: {e}")

    def save(self):
        os.makedirs(os.path.dirname(PLAYER_DB_PATH), exist_ok=True)
        try:
            with open(PLAYER_DB_PATH, "w") as f:
                json.dump({pid: p.to_dict() for pid, p in self._db.items()}, f, indent=2)
        except Exception as e:
            log.error(f"PlayerDB save: {e}")

    def get(self, pid: str, name: str = "") -> PlayerProfile:
        if pid not in self._db:
            self._db[pid] = PlayerProfile.new(pid, name or pid)
        return self._db[pid]

    def count(self) -> int:
        return len(self._db)

    def all_as_dicts(self) -> list[dict]:
        return [p.to_dict() for p in sorted(
            self._db.values(), key=lambda p: p.matches_seen, reverse=True
        )]

    def commit_match(self, live: LivePlayerState):
        """Update EMA behavioural metrics after a match."""
        p = self.get(live.primary_id, live.name)
        a = EMA_ALPHA

        def ema(old, new): return (1 - a) * old + a * new

        p.name = live.name

        # EMA for behavioural metrics
        new_agg = live.aggression_score
        new_eff = live.efficiency_score
        p.aggression_avg       = ema(p.aggression_avg,       new_agg)
        p.efficiency_avg       = ema(p.efficiency_avg,       new_eff)
        p.risk_avg             = ema(p.risk_avg,             live.risk_score)
        p.boost_efficiency_avg = ema(p.boost_efficiency_avg, live.boost_efficiency)

        # Variance tracking (for confidence quality)
        p.aggression_var = ema(p.aggression_var, (new_agg - p.aggression_avg) ** 2)
        p.efficiency_var = ema(p.efficiency_var, (new_eff - p.efficiency_avg) ** 2)

        mins = live.elapsed_minutes()
        p.demo_rate  = ema(p.demo_rate,  live.demos   / mins)
        p.shot_rate  = ema(p.shot_rate,  live.shots   / mins)
        p.touch_rate = ema(p.touch_rate, live.touches / mins)

        p.matches_seen  += 1
        p.last_seen      = time.time()
        p.estimated_rank = _rank(p)
        self.save()

    def commit_matchup(self, opponent_pid: str, local_pid: str, local_won: bool):
        """Record the result of a head-to-head matchup."""
        if not opponent_pid or not local_pid:
            return
        p = self.get(opponent_pid)
        if local_pid not in p.matchups:
            p.matchups[local_pid] = {"wins": 0, "losses": 0}
        if local_won:
            p.matchups[local_pid]["wins"]   += 1
        else:
            p.matchups[local_pid]["losses"] += 1
        log.info(
            f"Matchup: {p.name} vs local — "
            f"{'W' if local_won else 'L'} "
            f"({p.matchups[local_pid]['wins']}W-{p.matchups[local_pid]['losses']}L)"
        )
        self.save()


def _rank(p: PlayerProfile) -> str:
    s = p.efficiency_avg * 0.5 + (1 - p.risk_avg) * 0.3 + min(p.touch_rate / 15, 1) * 0.2
    if s >= 0.75: return "Grand Champ+"
    if s >= 0.60: return "Diamond / Champ"
    if s >= 0.45: return "Platinum / Diamond"
    if s >= 0.30: return "Gold / Platinum"
    return "Bronze / Silver"
