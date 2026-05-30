"""
engine/motivator.py
Fatigue message is now distinct from tilt message.
Tilt  = efficiency drops (frustration/rushing)
Fatigue = efficiency AND aggression both drop (mentally/physically tired)
"""
from __future__ import annotations
from models.self_profile import SelfProfile
from models.session_record import MatchRecord


def generate(
    profile:         SelfProfile,
    record:          MatchRecord,
    tilt:            bool,
    fatigue:         bool,
    session_records: list[MatchRecord],
) -> str:

    streak  = profile.current_streak
    eff     = record.efficiency
    avg_eff = profile.avg_efficiency
    acc     = record.shot_accuracy
    won     = record.won

    # On first few matches, don't compare against the default 0.5 baseline
    if profile.total_matches < 3:
        if won:
            return f"First win recorded. The system is now learning your baseline — tips improve each match."
        else:
            return f"First match logged. Keep playing — analysis improves as your baseline builds."

    # Fatigue — highest priority (different advice to tilt)
    if fatigue:
        return (
            f"Both your efficiency and activity level have dropped across "
            f"the last few games — that's a fatigue pattern, not a skill issue. "
            f"Stop queuing for tonight. Come back fresh."
        )

    # Tilt — efficiency only
    if tilt:
        return (
            f"Your efficiency has dropped across the last {len(session_records)} games. "
            f"This is a tilt pattern — take 10 minutes before queuing again."
        )

    session_effs  = [r.efficiency  for r in session_records]
    trending_up   = len(session_effs) >= 3 and session_effs[-1] > session_effs[-3]
    trending_down = len(session_effs) >= 3 and session_effs[-1] < session_effs[-3] - 0.10

    # Long win streaks
    if streak >= 5:
        return f"5 wins in a row. You're locked in — don't start gambling now. Keep the reads clean."
    if streak >= 3:
        return f"{streak} win streak. Efficiency is {eff:.0%} — above your avg. Ride this."

    # Long loss streaks
    if streak <= -4:
        return (
            f"{abs(streak)} in a row. Stop. Your avg efficiency is {avg_eff:.0%} "
            f"and you're at {eff:.0%} this match. Come back fresh."
        )
    if streak <= -2:
        return (
            f"Down {abs(streak)}. Shot accuracy {acc:.0%}. "
            f"{'Shooting too much — wait for better looks.' if acc < 0.25 else 'The shots are going in — rotations are the issue.'}"
        )

    # Won
    if won:
        if eff > avg_eff + 0.10:
            return f"Clean win. Efficiency {eff:.0%} — {(eff - avg_eff):.0%} above your average. This is your level."
        if trending_up:
            return f"Win and trending up across the session. Keep the same approach."
        return f"Good win. Efficiency {eff:.0%}. {'Shot accuracy was excellent.' if acc > 0.5 else 'Work on shot selection next game.'}"

    # Lost
    if trending_down:
        return (
            f"Performance dipping across the session. "
            f"Efficiency dropped to {eff:.0%}. Consider wrapping up for today."
        )
    if eff > avg_eff:
        return f"Loss but above your average ({eff:.0%} vs {avg_eff:.0%}). That's a good loss — keep queuing."
    if record.saves >= 2:
        return f"You made {record.saves} saves — the defence was there. Goals need more looks."
    return (
        f"Efficiency {eff:.0%}, avg is {avg_eff:.0%}. "
        f"One thing to fix: {'shot selection' if acc < 0.3 else 'touch quality in transition'}."
    )
