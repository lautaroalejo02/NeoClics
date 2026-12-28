"""Compact inline summary and version-to-version comparison.

The summary is injected into the agent's context on EVERY render, so it
is capped: one headline line plus at most ``MAX_ALARM_LINES`` alarm
lines (worst first), each with its fix. Everything else lives in
metrics.json.
"""

from __future__ import annotations

import math

from ..schemas.metrics import Alarm, AlarmRef, BalanceReport, Metrics, MetricsDelta
from .alarms import SEVERITY_RANK, sort_alarms
from .balance import _ROLE

__all__ = ["summarize", "compare_metrics", "MAX_ALARM_LINES"]

MAX_ALARM_LINES = 5
_TAG = {"error": "PROBLEM", "warn": "warning", "info": "info"}


def _n(count: int, one: str) -> str:
    return f"{count} {one}" if count == 1 else f"{count} {one}s"


def _where(a: Alarm) -> str:
    parts = []
    if a.bar is not None:
        parts.append(f"bar {a.bar}" + (f" beat {a.beat:g}" if a.beat and a.beat != 1.0 else ""))
    if a.count and a.count > 1:
        parts.append(f"x{a.count}")
    return f" [{', '.join(parts)}]" if parts else ""


def summarize(m: Metrics) -> str:
    lo = m.loudness
    head = f"{m.version}: {lo.integrated_lufs:.1f} LUFS"
    if lo.target_lufs is not None:
        head += f" (target {lo.target_lufs:g})"
    head += f", peak {lo.true_peak_dbtp:+.1f} dBTP"
    if lo.plr_db is not None:
        head += f", PLR {lo.plr_db:.1f}"
    counts = {s: sum(1 for a in m.alarms if a.severity == s) for s in SEVERITY_RANK}
    if counts["error"] or counts["warn"]:
        head += f" | {_n(counts['error'], 'problem')}, {_n(counts['warn'], 'warning')}"
    else:
        head += " | no problems in the checks that ran" if m.skipped else " | no problems detected"
    lines = [head]
    shown = [a for a in sort_alarms(m.alarms) if a.severity != "info"][:MAX_ALARM_LINES]
    if len(shown) < MAX_ALARM_LINES:
        infos = [a for a in sort_alarms(m.alarms) if a.severity == "info"]
        shown += infos[: max(0, min(2, MAX_ALARM_LINES - len(shown)))]
    # the balance readout is always inlined: it answers "what sits where
    # in the mix" even when nothing alarms (WP18)
    bal = next((a for a in m.alarms if a.code == "balance"), None)
    if bal is not None and bal not in shown:
        shown.append(bal)
    for a in shown:
        line = f"- {_TAG[a.severity]} {a.code}{_where(a)}: {a.message}"
        if a.fix:
            line += f" -> {a.fix}"
        lines.append(line)
    rest = len(m.alarms) - len(shown)
    if rest > 0:
        lines.append(f"(+{rest} more in metrics.json)")
    if m.skipped:
        lines.append("Not checked: " + "; ".join(m.skipped))
    return "\n".join(lines)


def _key(a: Alarm | AlarmRef) -> tuple[str, str | None]:
    return a.code, a.track


def _anchor(role: str, report: BalanceReport) -> tuple[str, float] | None:
    """(label, level) the role's balance is read against.

    kick/drums are read against the loudest melodic role; everything
    else against the kit (kick + drums pooled) — the genre's anchor.
    Falls back to the loudest role. Returns the label so notes read
    "relative to the drums" even when kick and rest-of-drums trade
    places between versions.
    """
    lv = {r: rb.level_db for r, rb in report.roles.items()}
    if role in ("kick", "drums"):
        ref = max((r for r in ("sample", "other") if r in lv), key=lambda r: lv[r], default=None)
        if ref is not None:
            return _ROLE[ref], lv[ref]
    else:
        kit = [lv[r] for r in ("kick", "drums") if r in lv]
        if kit:
            return "the drums", -0.691 + 10.0 * math.log10(
                sum(10.0 ** ((x + 0.691) / 10.0) for x in kit)
            )
    ref = report.loudest
    if ref is None or ref == role or ref not in lv:
        return None
    return _ROLE[ref], lv[ref]


def _balance_notes(a: Metrics, b: Metrics, d: MetricsDelta) -> list[str]:
    """Role balance changes between two versions, in English."""
    notes: list[str] = []
    la = a.balance.roles
    lb = b.balance.roles
    order = {r: i for i, r in enumerate(("sample", "bass", "kick", "drums", "other"))}
    for role in sorted(set(la) & set(lb), key=lambda r: order.get(r, 99)):
        d.balance_delta_db[role] = round(lb[role].level_db - la[role].level_db, 1)
        pa, pb = _anchor(role, a.balance), _anchor(role, b.balance)
        if pa is None or pb is None or pa[0] != pb[0]:
            continue
        gap = (lb[role].level_db - pb[1]) - (la[role].level_db - pa[1])
        if abs(gap) < 2.0:
            continue
        verb = "rose" if gap > 0 else "dropped"
        notes.append(f"{_ROLE[role]} {verb} {abs(gap):.0f} dB relative to {pa[0]}")
    return notes


def _ref(a: Alarm) -> AlarmRef:
    return AlarmRef(code=a.code, severity=a.severity, track=a.track, message=a.message)


def _share_db(m: Metrics, bands: tuple[str, ...]) -> float | None:
    vals = [m.spectral.mix_detail_db.get(b) for b in bands]
    if any(v is None for v in vals):
        return None
    import math

    return 10.0 * math.log10(sum(10 ** (v / 10.0) for v in vals))  # type: ignore[operator]


def compare_metrics(a: Metrics, b: Metrics, *, same_db: float = 0.5) -> MetricsDelta:
    """Delta from version ``a`` to version ``b`` (b relative to a)."""
    d = MetricsDelta(version_a=a.version, version_b=b.version)
    notes: list[str] = []
    d.lufs_delta = round(b.loudness.integrated_lufs - a.loudness.integrated_lufs, 2)
    d.true_peak_delta_db = round(b.loudness.true_peak_dbtp - a.loudness.true_peak_dbtp, 2)
    if a.loudness.plr_db is not None and b.loudness.plr_db is not None:
        d.plr_delta_db = round(b.loudness.plr_db - a.loudness.plr_db, 2)
    d.loudness = (
        "same" if abs(d.lufs_delta) < same_db else "louder" if d.lufs_delta > 0 else "quieter"
    )
    if d.loudness != "same":
        notes.append(
            f"{'louder' if d.loudness == 'louder' else 'quieter'} ({d.lufs_delta:+.1f} LU)"
        )
    hi_a, hi_b = _share_db(a, ("presence", "air")), _share_db(b, ("presence", "air"))
    lo_a, lo_b = _share_db(a, ("sub", "bass")), _share_db(b, ("sub", "bass"))
    if hi_a is None or hi_b is None:  # older metrics: coarse bands
        hi_a = a.spectral.mix.high_db - a.spectral.mix.mid_db
        hi_b = b.spectral.mix.high_db - b.spectral.mix.mid_db
    if lo_a is None or lo_b is None:
        lo_a = a.spectral.mix.low_db - a.spectral.mix.mid_db
        lo_b = b.spectral.mix.low_db - b.spectral.mix.mid_db
    d.high_delta_db = round(hi_b - hi_a, 2)
    d.low_delta_db = round(lo_b - lo_a, 2)
    d.brightness = (
        "same" if abs(d.high_delta_db) < 1.0 else "brighter" if d.high_delta_db > 0 else "darker"
    )
    d.low_end = (
        "same" if abs(d.low_delta_db) < 1.0 else "heavier" if d.low_delta_db > 0 else "lighter"
    )
    if d.brightness != "same":
        notes.append(
            f"{'brighter' if d.brightness == 'brighter' else 'darker'} "
            f"({d.high_delta_db:+.1f} dB up top)"
        )
    if d.low_end != "same":
        notes.append(
            f"{'heavier' if d.low_end == 'heavier' else 'lighter'} low end "
            f"({d.low_delta_db:+.1f} dB)"
        )
    if a.technical and b.technical:
        for tid, lb in b.technical.tracks.items():
            la = a.technical.tracks.get(tid)
            if la is not None and lb.rms_dbfs > -140 and la.rms_dbfs > -140:
                delta = round(lb.rms_dbfs - la.rms_dbfs, 2)
                d.track_level_delta_db[tid] = delta
                if abs(delta) >= 2.0:
                    notes.append(f"`{tid}` {delta:+.1f} dB")
    if a.balance and b.balance:
        notes += _balance_notes(a, b, d)
    keys_a = {_key(x): x for x in a.alarms if x.severity != "info"}
    keys_b = {_key(x): x for x in b.alarms if x.severity != "info"}
    d.alarms_fixed = [_ref(x) for k, x in keys_a.items() if k not in keys_b]
    d.alarms_introduced = [_ref(x) for k, x in keys_b.items() if k not in keys_a]
    d.alarms_kept = [_ref(x) for k, x in keys_b.items() if k in keys_a]
    if d.alarms_fixed:
        notes.append("fixed: " + ", ".join(x.code for x in d.alarms_fixed))
    if d.alarms_introduced:
        notes.append("new: " + ", ".join(x.code for x in d.alarms_introduced))
    d.notes = notes
    return d
