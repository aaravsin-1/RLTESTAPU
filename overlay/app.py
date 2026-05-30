"""
overlay/app.py

New in this build:
- Trend arrow next to AGG meter (↑ ↓)
- Matchup record in opponent card header (vs you: 2W-1L)
- Momentum badge on opponent card (PRESSING / FADING)
- Session sparkline in self panel (last 5 match dots)
- Boost shown as N/A when API field unreliable
"""
from __future__ import annotations
import sys
import time
import queue as _queue

from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame, QMenu, QAction,
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QPainter

from config import UI_SCALE

# ── Palette ───────────────────────────────────────────────────────────────────
PANEL  = "rgba(12,20,30,205)"
BORDER = "#1a2535"
ACCENT = "#00e5ff"
RED    = "#ff4060"
ORANGE = "#ffaa20"
GREEN  = "#a0ff40"
GOLD   = "#ffd060"
TEXT   = "#c8dae8"
TDIM   = "#4a6880"
BLUE_T = "#0060ff"
ORG_T  = "#ff6000"

APP_STYLE = f"""
QWidget     {{ background:transparent; color:{TEXT};
               font-family:'Segoe UI',Arial,sans-serif; }}
QLabel      {{ background:transparent; }}
QPushButton {{ background:transparent; color:{TDIM}; border:none; padding:1px 5px; }}
QPushButton:hover {{ color:{ACCENT}; }}
"""

def S(n): return max(8, int(n * UI_SCALE))   # scale helper


def L(text="", color=TEXT, bold=False, size=12, align=Qt.AlignLeft) -> QLabel:
    lb = QLabel(text)
    lb.setStyleSheet(
        f"color:{color};font-size:{S(size)}px;"
        f"font-weight:{'700' if bold else '400'};"
    )
    lb.setAlignment(align)
    return lb


def hsep() -> QFrame:
    f = QFrame(); f.setFrameShape(QFrame.HLine)
    f.setStyleSheet(f"background:#1a2535;max-height:1px;min-height:1px;")
    return f


class MeterBar(QWidget):
    def __init__(self, value=0.0, color=ACCENT, h=4):
        super().__init__()
        self._v = value; self._c = color
        self.setFixedHeight(S(h)); self.setMinimumWidth(40)

    def set_value(self, v: float):
        self._v = max(0.0, min(1.0, v)); self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(0, 0, self.width(), self.height(), QColor(255, 255, 255, 18))
        fw = int(self._v * self.width())
        if fw > 0:
            p.fillRect(0, 0, fw, self.height(), QColor(self._c))


# ── Sparkline (session last-5 dots) ──────────────────────────────────────────
class Sparkline(QWidget):
    """5 coloured dots showing last 5 match results. Green=win, Red=loss."""
    def __init__(self):
        super().__init__()
        self._results: list[bool] = []
        self.setFixedHeight(S(10))
        self.setMinimumWidth(S(50))

    def set_results(self, results: list[bool]):
        self._results = results[-5:]
        self.update()

    def paintEvent(self, _):
        p   = QPainter(self)
        r   = S(4)
        gap = S(7)
        y   = self.height() // 2
        x   = 0
        for won in self._results:
            color = QColor(GREEN) if won else QColor(RED)
            p.setBrush(color)
            p.setPen(Qt.NoPen)
            p.drawEllipse(x, y - r//2, r, r)
            x += gap


# ── Opponent Card ─────────────────────────────────────────────────────────────
class OpponentCard(QFrame):
    def __init__(self):
        super().__init__()
        self._tip_labels: list[QLabel] = []
        self._build()

    def _build(self):
        self.setStyleSheet(
            f"QFrame{{background:{PANEL};border:1px solid {BORDER};"
            f"border-left:3px solid {BORDER};border-radius:3px;}}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6); root.setSpacing(3)

        # ── Header ───────────────────────────────────────────────
        hdr = QHBoxLayout(); hdr.setSpacing(5)
        self._name    = L("", TEXT, bold=True, size=13)
        self._style   = L("", TDIM, size=9)
        self._matchup = L("", TDIM, size=9)   # "vs you: 2W-1L"
        self._conf    = L("●", "#3a5070", size=10)
        hdr.addWidget(self._name)
        hdr.addWidget(self._style)
        hdr.addStretch()
        hdr.addWidget(self._matchup)
        hdr.addWidget(self._conf)
        root.addLayout(hdr)

        # ── Momentum badge ────────────────────────────────────────
        self._momentum = L("", ORANGE, bold=True, size=9)
        root.addWidget(self._momentum)

        # ── Stats row ─────────────────────────────────────────────
        sr = QHBoxLayout(); sr.setSpacing(8)
        self._sv: dict[str, QLabel] = {}
        for key, lbl in [("G","G"),("SH","SH"),("SV","SV"),
                          ("TCH","TCH"),("DM","DM"),("ACC","ACC")]:
            col = QVBoxLayout(); col.setSpacing(0)
            v = L("–", TEXT, bold=True, size=14, align=Qt.AlignHCenter)
            t = L(lbl,  TDIM, size=8,  align=Qt.AlignHCenter)
            col.addWidget(v); col.addWidget(t)
            self._sv[key] = v; sr.addLayout(col)
        root.addLayout(sr)

        # ── Meters (AGG / EFF / RSK) ──────────────────────────────
        self._bars: dict[str, MeterBar] = {}
        self._pcts: dict[str, QLabel]   = {}
        self._trnds: dict[str, QLabel]  = {}
        for lbl, color in [("AGG", RED), ("EFF", GREEN), ("RSK", ORANGE)]:
            row = QHBoxLayout(); row.setSpacing(5)
            row.addWidget(L(lbl, TDIM, size=8), 0)
            bar = MeterBar(0.0, color); self._bars[lbl] = bar
            row.addWidget(bar, 1)
            pct = L("0%", TDIM, size=8); self._pcts[lbl] = pct
            row.addWidget(pct, 0)
            # Trend arrow — only on AGG
            if lbl == "AGG":
                tr = L("", ACCENT, bold=True, size=9)
                self._trnds[lbl] = tr
                row.addWidget(tr, 0)
            root.addLayout(row)

        # ── Deviation badge ───────────────────────────────────────
        self._dev = L("", ORANGE, size=9); root.addWidget(self._dev)

        # ── Tips ─────────────────────────────────────────────────
        self._tips_lay = QVBoxLayout(); self._tips_lay.setSpacing(2)
        root.addLayout(self._tips_lay)

    def update(self, data: dict, trend: str = "", momentum: str = "unknown",
               matchup: dict = None):
        stats = data.get("stats",    {})
        live  = data.get("live",     {})
        hist  = data.get("history",  {})
        dev   = data.get("deviation",{})
        tips  = data.get("tips",     [])

        # Team colour border
        c = BLUE_T if data.get("team_num", 1) == 0 else ORG_T
        self.setStyleSheet(
            f"QFrame{{background:{PANEL};border:1px solid {BORDER};"
            f"border-left:3px solid {c};border-radius:3px;}}"
        )

        self._name.setText(data.get("name","?"))
        self._style.setText(hist.get("playstyle","").upper())

        # Confidence dot
        conf_c = {"none":"#3a5070","low":ORANGE,"medium":ORANGE,"high":GREEN}
        self._conf.setStyleSheet(
            f"color:{conf_c.get(hist.get('confidence','none'),'#3a5070')};"
            f"font-size:{S(10)}px;"
        )
        self._conf.setToolTip(
            f"Confidence: {hist.get('confidence','none')} "
            f"({hist.get('matches',0)} matches)"
        )

        # Matchup record
        if matchup and matchup.get("matches", 0) >= 1:
            w = matchup["wins"]; l = matchup["losses"]
            self._matchup.setText(f"vs you: {w}W-{l}L")
            col = GREEN if w > l else RED if l > w else TDIM
            self._matchup.setStyleSheet(f"color:{col};font-size:{S(9)}px;")
        else:
            self._matchup.setText("")

        # Momentum badge
        if momentum == "pressing":
            self._momentum.setText("▲ PRESSING")
            self._momentum.setStyleSheet(f"color:{RED};font-size:{S(9)}px;font-weight:700;")
        elif momentum == "fading":
            self._momentum.setText("▼ FADING")
            self._momentum.setStyleSheet(f"color:{ACCENT};font-size:{S(9)}px;font-weight:700;")
        else:
            self._momentum.setText("")

        # Stats
        sh = stats.get("shots",0); gl = stats.get("goals",0)
        acc = gl/sh if sh>0 else 0.0
        self._sv["G"].setText(str(gl))
        self._sv["SH"].setText(str(sh))
        self._sv["SV"].setText(str(stats.get("saves",0)))
        self._sv["TCH"].setText(str(stats.get("touches",0)))
        self._sv["DM"].setText(str(stats.get("demos",0)))
        self._sv["ACC"].setText(f"{acc:.0%}")
        self._sv["ACC"].setStyleSheet(
            f"color:{'#a0ff40' if acc>0.5 else '#ffaa20' if acc>0.25 else '#ff4060'};"
            f"font-size:{S(14)}px;font-weight:700;"
        )

        # Meters + trend
        for key, src in [("AGG","aggression"),("EFF","efficiency"),("RSK","risk")]:
            v = live.get(src, 0.0)
            self._bars[key].set_value(v)
            self._pcts[key].setText(f"{v:.0%}")

        # AGG trend arrow
        if "AGG" in self._trnds:
            self._trnds["AGG"].setText(trend)
            col = RED if trend == "↑" else ACCENT if trend == "↓" else ""
            if col:
                self._trnds["AGG"].setStyleSheet(
                    f"color:{col};font-size:{S(9)}px;font-weight:700;"
                )

        # Deviation
        self._dev.setText(
            "▲ MORE AGGRESSIVE THAN USUAL" if dev.get("aggressive")
            else "▼ MORE PASSIVE THAN USUAL" if dev.get("passive") else ""
        )

        # Tips
        for lb in self._tip_labels: lb.setParent(None)
        self._tip_labels.clear()
        tip_c = {"critical": RED, "warn": ORANGE, "info": ACCENT}
        for tip in tips[:3]:
            lvl = ("critical"
                   if any(w in tip for w in ("FAKE","⚡","VERY","commits","PRESSING"))
                   else "warn"
                   if any(w in tip for w in ("Demo","pressure","aggress","passive","FADING"))
                   else "info")
            icon = {"critical":"⚡","warn":"⚠","info":"·"}[lvl]
            lb = L(f"{icon} {tip}", tip_c[lvl], size=10)
            lb.setWordWrap(True)
            self._tips_lay.addWidget(lb)
            self._tip_labels.append(lb)


# ── Self Panel ────────────────────────────────────────────────────────────────
class SelfPanel(QFrame):
    def __init__(self):
        super().__init__()
        self.setStyleSheet(
            f"QFrame{{background:{PANEL};border:1px solid {BORDER};"
            f"border-left:3px solid {ACCENT};border-radius:3px;}}"
        )
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6); root.setSpacing(3)

        # Header: name | record | streak | sparkline
        hdr = QHBoxLayout(); hdr.setSpacing(5)
        self._name    = L("YOU",  ACCENT, bold=True, size=12)
        self._streak  = L("–",    TEXT,   bold=True, size=14)
        self._rec     = L("",     TDIM,   size=10)
        self._spark   = Sparkline()
        hdr.addWidget(self._name)
        hdr.addStretch()
        hdr.addWidget(self._spark)
        hdr.addWidget(self._rec)
        hdr.addWidget(self._streak)
        root.addLayout(hdr)

        # Stats row
        sr = QHBoxLayout(); sr.setSpacing(8)
        self._sv: dict[str, QLabel] = {}
        for key, lbl in [("G","G"),("SH","SH"),("SV","SV"),
                          ("TCH","TCH"),("BST","BST")]:
            col = QVBoxLayout(); col.setSpacing(0)
            v = L("–",  TEXT, bold=True, size=14, align=Qt.AlignHCenter)
            t = L(lbl,  TDIM, size=8,   align=Qt.AlignHCenter)
            col.addWidget(v); col.addWidget(t)
            self._sv[key] = v; sr.addLayout(col)
        root.addLayout(sr)

        # Efficiency bar
        er = QHBoxLayout(); er.setSpacing(5)
        er.addWidget(L("EFF", TDIM, size=8))
        self._eff_bar = MeterBar(0.0, GREEN)
        er.addWidget(self._eff_bar, 1)
        self._eff_pct = L("0%", TDIM, size=8)
        er.addWidget(self._eff_pct)
        root.addLayout(er)

        # Motivator
        self._mot = L("", TDIM, size=10)
        self._mot.setWordWrap(True)
        self._mot.setStyleSheet(
            f"color:{TDIM};font-size:{S(10)}px;font-style:italic;"
        )
        root.addWidget(self._mot)

    def update(self, self_data: dict, profile: dict,
               last_report: dict, spark: list[bool]):
        if not self_data: return

        self._name.setText(f"YOU: {self_data.get('name','dogmiv')}")
        self._spark.set_results(spark)

        # Show TODAY's streak (resets daily) as primary streak
        # All-time streak shown as secondary in record line
        sk = profile.get("session_streak_type", "none")
        sc = GREEN if sk=="win" else RED if sk=="loss" else TEXT
        self._streak.setText(profile.get("session_streak_label", "–"))
        self._streak.setStyleSheet(
            f"color:{sc};font-size:{S(14)}px;font-weight:700;"
        )
        self._streak.setToolTip(
            f"Today's streak. All-time: {profile.get('streak_label','–')}"
        )

        sw = profile.get("session_wins",    0)
        sm = profile.get("session_matches", 0)
        self._rec.setText(f"{sw}W-{sm-sw}L TODAY")

        self._sv["G"].setText(str(self_data.get("goals",  0)))
        self._sv["SH"].setText(str(self_data.get("shots", 0)))
        self._sv["SV"].setText(str(self_data.get("saves", 0)))
        self._sv["TCH"].setText(str(self_data.get("touches",0)))

        boost = self_data.get("boost", 0)
        self._sv["BST"].setText(f"{boost}%")
        bc = GREEN if boost>60 else ORANGE if boost>25 else RED
        self._sv["BST"].setStyleSheet(
            f"color:{bc};font-size:{S(14)}px;font-weight:700;"
        )

        eff = self_data.get("efficiency", 0.0)
        self._eff_bar.set_value(eff)
        self._eff_pct.setText(f"{eff:.0%}")

        if last_report and last_report.get("motivator"):
            self._mot.setText(f'"{last_report["motivator"]}"')


# ── Match Bar ─────────────────────────────────────────────────────────────────
class MatchBar(QFrame):
    def __init__(self):
        super().__init__()
        self.setStyleSheet(
            f"QFrame{{background:{PANEL};border:1px solid {BORDER};border-radius:3px;}}"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10,4,10,4); lay.setSpacing(6)

        self._bn = L("BLUE",   BLUE_T, bold=True, size=11)
        self._bs = L("–",      BLUE_T, bold=True, size=22)
        self._os = L("–",      ORG_T,  bold=True, size=22, align=Qt.AlignRight)
        self._on = L("ORANGE", ORG_T,  bold=True, size=11, align=Qt.AlignRight)
        self._tm = L("5:00",   ACCENT, bold=True, size=18, align=Qt.AlignHCenter)
        self._ot = L("",       GOLD,   bold=True, size=9,  align=Qt.AlignHCenter)

        lay.addWidget(self._bn); lay.addWidget(self._bs); lay.addStretch()
        mid = QVBoxLayout(); mid.setSpacing(0)
        mid.addWidget(self._tm); mid.addWidget(self._ot)
        lay.addLayout(mid)
        lay.addStretch()
        lay.addWidget(self._os); lay.addWidget(self._on)

    def set_time(self, seconds: int, overtime: bool,
                 has_winner: bool, winner: str):
        self._tm.setText(f"{seconds//60}:{seconds%60:02d}")
        if has_winner:
            self._ot.setText(f"🏆 {winner.upper()} WIN")
            self._ot.setStyleSheet(
                f"color:{GREEN};font-size:{S(9)}px;font-weight:700;"
            )
        elif overtime:
            self._ot.setText("OVERTIME")
            self._ot.setStyleSheet(
                f"color:{GOLD};font-size:{S(9)}px;font-weight:700;"
            )
        else:
            self._ot.setText("")

    def update(self, match: dict):
        self.set_time(
            match.get("time_seconds", 300),
            match.get("overtime",     False),
            match.get("has_winner",   False),
            match.get("winner",       ""),
        )
        for team in match.get("teams", []):
            c     = "#" + team.get("color","0060FF")
            name  = team.get("name","TEAM").upper()[:12]
            score = str(team.get("score",0))
            if team.get("team_num",0) == 0:
                self._bn.setText(name)
                self._bn.setStyleSheet(
                    f"color:{c};font-size:{S(11)}px;font-weight:700;"
                )
                self._bs.setText(score)
                self._bs.setStyleSheet(
                    f"color:{c};font-size:{S(22)}px;font-weight:700;"
                )
            else:
                self._on.setText(name)
                self._on.setStyleSheet(
                    f"color:{c};font-size:{S(11)}px;font-weight:700;"
                )
                self._os.setText(score)
                self._os.setStyleSheet(
                    f"color:{c};font-size:{S(22)}px;font-weight:700;"
                )


# ── Post-Match Popup ──────────────────────────────────────────────────────────
class PostMatchPopup(QWidget):
    def __init__(self):
        super().__init__(None,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowOpacity(0.96)
        self._drag_pos = None
        self._build()
        self.hide()

    def _build(self):
        outer = QVBoxLayout(self); outer.setContentsMargins(0,0,0,0)
        box = QFrame()
        box.setStyleSheet(
            f"QFrame{{background:rgba(8,14,22,240);"
            f"border:1px solid {ACCENT};border-radius:5px;}}"
        )
        lay = QVBoxLayout(box)
        lay.setContentsMargins(12,10,12,12); lay.setSpacing(7)
        outer.addWidget(box)

        tr = QHBoxLayout(); tr.setSpacing(6)
        tr.addWidget(L("POST-MATCH REPORT", ACCENT, bold=True, size=10))
        tr.addStretch()
        self._res = L("", TEXT, bold=True, size=24)
        self._scr = L("", TDIM, size=13)
        btn = QPushButton("×")
        btn.setStyleSheet(f"color:{RED};font-size:{S(16)}px;")
        btn.clicked.connect(self.hide)
        tr.addWidget(self._res); tr.addWidget(self._scr); tr.addWidget(btn)
        lay.addLayout(tr); lay.addWidget(hsep())

        self._mot = L("", TEXT, size=11)
        self._mot.setWordWrap(True)
        self._mot.setStyleSheet(
            f"color:{TEXT};font-size:{S(11)}px;font-style:italic;"
            f"background:rgba(0,229,255,0.06);padding:7px;border-radius:3px;"
        )
        lay.addWidget(self._mot)

        sw = QHBoxLayout(); sw.setSpacing(8)
        sf = QFrame()
        sf.setStyleSheet(
            f"QFrame{{background:rgba(160,255,64,0.05);"
            f"border:1px solid rgba(160,255,64,0.2);border-radius:3px;}}"
        )
        self._sl = QVBoxLayout(sf)
        self._sl.setContentsMargins(8,6,8,6); self._sl.setSpacing(2)
        self._sl.addWidget(L("✓ STRENGTHS", GREEN, bold=True, size=9))
        sw.addWidget(sf)

        wf = QFrame()
        wf.setStyleSheet(
            f"QFrame{{background:rgba(255,64,96,0.05);"
            f"border:1px solid rgba(255,64,96,0.2);border-radius:3px;}}"
        )
        self._wl = QVBoxLayout(wf)
        self._wl.setContentsMargins(8,6,8,6); self._wl.setSpacing(2)
        self._wl.addWidget(L("⚠ IMPROVE", RED, bold=True, size=9))
        sw.addWidget(wf)
        lay.addLayout(sw)

        lay.addWidget(L("DECISION AUDIT", ACCENT, bold=True, size=9))
        self._ml = QVBoxLayout(); self._ml.setSpacing(2); lay.addLayout(self._ml)

        lay.addWidget(hsep())
        lay.addWidget(L("TODAY'S TRAINING", ACCENT, bold=True, size=9))
        self._dl = QVBoxLayout(); self._dl.setSpacing(5); lay.addLayout(self._dl)

        self.setFixedWidth(S(430))

    @staticmethod
    def _clr(layout):
        while layout.count():
            it = layout.takeAt(0)
            if it.widget(): it.widget().deleteLater()

    def show_report(self, report: dict):
        won = report.get("won", False)
        self._res.setText("WIN" if won else "LOSS")
        self._res.setStyleSheet(
            f"color:{'#a0ff40' if won else '#ff4060'};"
            f"font-size:{S(24)}px;font-weight:700;"
        )
        dur = report.get("duration_secs", 0)
        self._scr.setText(
            f"  {report.get('team_score',0)} – {report.get('opp_score',0)}"
            f"  ·  {dur//60}:{dur%60:02d}"
        )
        self._mot.setText(f'"{report.get("motivator","")}"')

        self._clr(self._sl)
        self._sl.addWidget(L("✓ STRENGTHS", GREEN, bold=True, size=9))
        for s in report.get("strengths",[])[:3]:
            lb = L(f"· {s}", GREEN, size=10); lb.setWordWrap(True)
            self._sl.addWidget(lb)

        self._clr(self._wl)
        self._wl.addWidget(L("⚠ IMPROVE", RED, bold=True, size=9))
        for w in report.get("weaknesses",[])[:3]:
            lb = L(f"· {w}", RED, size=10); lb.setWordWrap(True)
            self._wl.addWidget(lb)

        self._clr(self._ml)
        sc = {"bad": RED, "warn": ORANGE, "good": GREEN}
        for m in report.get("moments",[])[:5]:
            lb = L(
                f"{m.get('icon','·')} [{m.get('time','–')}] {m.get('description','')}",
                sc.get(m.get("severity","warn"), TDIM), size=10
            )
            lb.setWordWrap(True); self._ml.addWidget(lb)
        if not report.get("moments"):
            self._ml.addWidget(L("No significant moments detected.", TDIM, size=10))

        self._clr(self._dl)
        for d in report.get("drills",[])[:2]:
            self._dl.addWidget(
                L(f"📚 {d.get('title','')}  ·  {d.get('time','')}", ACCENT, bold=True, size=10)
            )
            wh = L(d.get("why",""), TDIM, size=9)
            wh.setWordWrap(True); self._dl.addWidget(wh)
            dr = L("  |  ".join(d.get("drills",[])[:2]), TEXT, size=9)
            dr.setWordWrap(True); self._dl.addWidget(dr)

        self.adjustSize()
        # Restore saved position if available
        saved = RLCoachOverlay._load_positions().get("popup")
        if saved:
            self.move(saved["x"], saved["y"])
        self.show(); self.raise_()
        QTimer.singleShot(50000, self.hide)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if e.buttons() == Qt.LeftButton and self._drag_pos:
            self.move(e.globalPos() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._drag_pos:
            self._drag_pos = None
            pos = self.pos()
            RLCoachOverlay._save_positions({
                **RLCoachOverlay._load_positions(),
                "popup": {"x": pos.x(), "y": pos.y()}
            })


# ── Main Overlay ──────────────────────────────────────────────────────────────
class RLCoachOverlay(QWidget):
    POSITIONS_FILE = "data/overlay_positions.json"

    @staticmethod
    def _load_positions() -> dict:
        import json, os
        try:
            if os.path.exists(RLCoachOverlay.POSITIONS_FILE):
                with open(RLCoachOverlay.POSITIONS_FILE) as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    @staticmethod
    def _save_positions(data: dict):
        import json, os
        os.makedirs("data", exist_ok=True)
        try:
            with open(RLCoachOverlay.POSITIONS_FILE, "w") as f:
                json.dump(data, f)
        except Exception:
            pass

    def __init__(self, state_queue: "_queue.Queue"):
        super().__init__()
        self._q             = state_queue
        self._drag_pos      = None
        self._collapsed     = False
        self._opp_cards:    dict[str, OpponentCard] = {}
        self._last_report   = None
        self._positions     = self._load_positions()

        # Clock interpolation
        self._clock_value      = 300
        self._clock_recv_at    = time.time()
        self._clock_overtime   = False
        self._clock_has_winner = False
        self._clock_winner     = ""
        self._match_active     = False

        self._init_window()
        self._build_ui()

        # 400ms poll — drains full queue each cycle
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start(400)

        # 1s clock tick — local interpolation
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(1000)

    def _init_window(self):
        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowOpacity(0.93)
        self.setStyleSheet(APP_STYLE)
        # Width is set dynamically in _update_overlay_width()
        # based on number of opponent cards
        scr = QApplication.primaryScreen().geometry()
        self._overlay_x_from_right = S(15)
        saved = self._positions.get("overlay")
        if saved:
            self.move(saved["x"], saved["y"])
        else:
            self.move(scr.width() - S(335), 20)

    def _build_ui(self):
        outer = QVBoxLayout(self); outer.setContentsMargins(0,0,0,0)

        self._box = QFrame()
        self._box.setStyleSheet(
            f"QFrame{{background:rgba(8,14,22,210);"
            f"border:1px solid {BORDER};border-radius:5px;}}"
        )
        lay = QVBoxLayout(self._box)
        lay.setContentsMargins(6,4,6,6); lay.setSpacing(4)
        outer.addWidget(self._box)

        # Title bar
        tb = QHBoxLayout(); tb.setSpacing(3)
        logo = L("RL COACH", ACCENT, bold=True, size=11)
        logo.setStyleSheet(
            f"color:{ACCENT};font-size:{S(11)}px;"
            f"font-weight:700;letter-spacing:2px;"
        )
        self._status = L("● WAITING", TDIM, size=9)
        self._dbsize = L("",          TDIM, size=9)
        self._mode   = L("",          TDIM, size=9)
        btn_col  = QPushButton("–")
        btn_col.setFixedSize(S(18), S(18))
        btn_col.clicked.connect(self._toggle_collapse)
        btn_quit = QPushButton("×")
        btn_quit.setFixedSize(S(18), S(18))
        btn_quit.setStyleSheet(f"color:{RED};font-size:{S(14)}px;")
        btn_quit.clicked.connect(QApplication.quit)
        tb.addWidget(logo); tb.addWidget(self._status)
        tb.addStretch()
        tb.addWidget(self._mode)
        tb.addWidget(self._dbsize)
        tb.addWidget(btn_col); tb.addWidget(btn_quit)
        lay.addLayout(tb)

        # Show mode in title bar
        from config import GAME_MODE
        self._mode.setText(GAME_MODE)

        self._mb = MatchBar(); lay.addWidget(self._mb)

        self._body = QWidget()
        bl = QVBoxLayout(self._body)
        bl.setContentsMargins(0,0,0,0); bl.setSpacing(4)
        bl.addWidget(L("OPPONENTS", TDIM, size=9))
        self._opp_lay = QHBoxLayout(); self._opp_lay.setSpacing(6)
        bl.addLayout(self._opp_lay)
        bl.addWidget(hsep())
        self._sp = SelfPanel(); bl.addWidget(self._sp)
        lay.addWidget(self._body)

        self._popup = PostMatchPopup()

    def _update_overlay_width(self):
        """Dynamically resize overlay width based on opponent count.
        Cards are horizontal — width grows, height stays constant."""
        n = max(len(self._opp_cards), 1)
        CARD_W = S(270)
        GAP    = S(6)
        PAD    = S(12)
        new_w  = n * CARD_W + (n-1) * GAP + PAD
        self.setFixedWidth(new_w)
        # Keep pinned to right edge of screen
        scr = QApplication.primaryScreen().geometry()
        self.move(scr.width() - new_w - self._overlay_x_from_right, self.y())

    def _toggle_collapse(self):
        self._collapsed = not self._collapsed
        self._body.setVisible(not self._collapsed)
        self.adjustSize()

    def _poll(self):
        snap = None
        try:
            while True:
                snap = self._q.get_nowait()
        except _queue.Empty:
            pass
        if snap is not None:
            self._apply(snap)

    def _tick_clock(self):
        if not self._match_active or self._clock_has_winner:
            return
        elapsed   = int(time.time() - self._clock_recv_at)
        estimated = max(0, self._clock_value - elapsed)
        self._mb.set_time(estimated, self._clock_overtime,
                          self._clock_has_winner, self._clock_winner)

    def _apply(self, snap: dict):
        match   = snap.get("match",  {})
        players = snap.get("players",[])
        self_d  = snap.get("self")
        profile = snap.get("self_profile", {})
        report  = snap.get("last_report")
        spark   = snap.get("session_spark", [])

        # Clock state
        ts = match.get("time_seconds", self._clock_value)
        if ts != self._clock_value:
            self._clock_value   = ts
            self._clock_recv_at = time.time()
        self._clock_overtime    = match.get("overtime",   False)
        self._clock_has_winner  = match.get("has_winner", False)
        self._clock_winner      = match.get("winner",     "")
        self._match_active      = match.get("active",     False)

        # Status
        if self._match_active:
            self._status.setText("● LIVE")
            self._status.setStyleSheet(f"color:{GREEN};font-size:{S(9)}px;")
        else:
            self._status.setText("● WAITING")
            self._status.setStyleSheet(f"color:{TDIM};font-size:{S(9)}px;")
        self._dbsize.setText(f"DB:{snap.get('db_size',0)}")

        self._mb.update(match)

        # Opponent cards
        opps          = [p for p in players if not p.get("is_self")]
        seen          = set()
        cards_changed = False

        for p in opps:
            pid = p.get("primary_id", p.get("name",""))
            seen.add(pid)
            if pid not in self._opp_cards:
                card = OpponentCard()
                card.setFixedWidth(S(270))
                self._opp_cards[pid] = card
                self._opp_lay.addWidget(card)
                cards_changed = True
            self._opp_cards[pid].update(
                p,
                trend    = p.get("trend",    ""),
                momentum = p.get("momentum",  "unknown"),
                matchup  = p.get("matchup"),
            )

        for pid in list(self._opp_cards):
            if pid not in seen:
                self._opp_cards[pid].setParent(None)
                del self._opp_cards[pid]
                cards_changed = True

        self._sp.update(self_d, profile, report, spark)

        if cards_changed:
            self._update_overlay_width()
            self.adjustSize()

        # Post-match popup
        if snap.get("report_ready") and report:
            rid = report.get("guid","")
            if rid != self._last_report:
                self._last_report = rid
                # show_report restores saved position automatically
                self._popup.show_report(report)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPos() - self.frameGeometry().topLeft()
        elif e.button() == Qt.MiddleButton:
            self._toggle_collapse()

    def mouseMoveEvent(self, e):
        if e.buttons() == Qt.LeftButton and self._drag_pos:
            self.move(e.globalPos() - self._drag_pos)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._drag_pos:
            self._drag_pos = None
            # Persist position so it survives restarts
            pos = self.pos()
            self._positions["overlay"] = {"x": pos.x(), "y": pos.y()}
            self._save_positions(self._positions)

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu{{background:{PANEL};border:1px solid {BORDER};"
            f"color:{TEXT};padding:4px;font-size:{S(11)}px;}}"
            f"QMenu::item:selected{{background:rgba(0,229,255,0.1);}}"
        )
        for label, val in [
            ("Opacity 80%",  0.80),
            ("Opacity 90%",  0.90),
            ("Opacity 100%", 1.00),
        ]:
            a = QAction(label, self)
            a.triggered.connect(lambda _, v=val: self.setWindowOpacity(v))
            menu.addAction(a)
        menu.addSeparator()
        qa = QAction("Quit", self); qa.triggered.connect(QApplication.quit)
        menu.addAction(qa)
        menu.exec_(e.globalPos())


def run_overlay(state_queue: "_queue.Queue"):
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("RL Coach")
    w = RLCoachOverlay(state_queue)
    w.show()
    app.exec_()
