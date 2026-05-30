from __future__ import annotations
import time
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class PlayerProfile:
    primary_id: str
    name:       str

    # EMA behavioural averages
    aggression_avg:       float = 0.50
    efficiency_avg:       float = 0.50
    risk_avg:             float = 0.50
    boost_efficiency_avg: float = 0.50
    demo_rate:            float = 0.00
    shot_rate:            float = 0.00
    touch_rate:           float = 0.00

    # Variance (for confidence quality)
    aggression_var: float = 0.0
    efficiency_var: float = 0.0

    matches_seen:   int   = 0
    last_seen:      float = field(default_factory=time.time)
    estimated_rank: Optional[str] = None

    # Matchup memory: {local_player_pid: {wins, losses}}
    matchups: dict = field(default_factory=dict)

    @property
    def confidence(self) -> str:
        from config import CONFIDENCE_LOW, CONFIDENCE_MED, CONFIDENCE_HIGH
        if self.matches_seen < CONFIDENCE_LOW:  return "none"
        if self.matches_seen < CONFIDENCE_MED:  return "low"
        if self.matches_seen < CONFIDENCE_HIGH: return "medium"
        return "high"

    @property
    def confidence_quality(self) -> str:
        """High variance lowers effective confidence even with many matches."""
        if self.matches_seen < 3:
            return self.confidence
        # High variance = inconsistent player = less reliable profile
        avg_var = (self.aggression_var + self.efficiency_var) / 2
        if avg_var > 0.04 and self.matches_seen < 10:
            return "low"   # demote if very inconsistent with few matches
        return self.confidence

    @property
    def playstyle(self) -> str:
        from config import mode_cfg
        mc = mode_cfg()
        a, e = self.aggression_avg, self.efficiency_avg
        agg_high = mc["agg_high"]
        agg_low  = mc["agg_low"]
        if a >= agg_high and e < 0.40:  return "Ball-Chaser"
        if a >= agg_high and e >= 0.40: return "Aggressive-Efficient"
        if a <  agg_low  and e >= 0.50: return "Calculated-Passive"
        if a <  agg_low  and e < 0.50:  return "Passive"
        return "Balanced"

    def matchup_record(self, local_pid: str) -> Optional[dict]:
        """Returns {wins, losses, matches} vs this specific local player."""
        if local_pid not in self.matchups:
            return None
        m = self.matchups[local_pid]
        return {
            "wins":    m.get("wins",   0),
            "losses":  m.get("losses", 0),
            "matches": m.get("wins", 0) + m.get("losses", 0),
        }

    def to_dict(self) -> dict:
        d = asdict(self)
        d["playstyle"]          = self.playstyle
        d["confidence"]         = self.confidence
        d["confidence_quality"] = self.confidence_quality
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "PlayerProfile":
        skip  = {"playstyle", "confidence", "confidence_quality"}
        valid = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in d.items() if k in valid and k not in skip})

    @classmethod
    def new(cls, pid: str, name: str) -> "PlayerProfile":
        return cls(primary_id=pid, name=name)
