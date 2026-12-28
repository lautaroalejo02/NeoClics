"""Spectral balance vs a dance-music reference tilt (spec 10, bullet 2)."""

from __future__ import annotations

import numpy as np

from ..schemas.metrics import (
    BAND_EDGES_HZ,
    DETAIL_BAND_EDGES_HZ,
    Alarm,
    SpectralBalance,
    SpectralReport,
)
from ..schemas.song import HighpassFx
from . import dsp
from .alarms import find_fx, fx_param_path, hp_fix, is_automated, lp_path, make_alarm
from .context import RenderContext

__all__ = ["measure_spectral", "reference_shares"]

_BAND_HZ_TXT = {
    "sub": "20-60 Hz",
    "bass": "60-250 Hz",
    "low_mid": "250-500 Hz",
    "mid": "500 Hz-2 kHz",
    "high_mid": "2-4 kHz",
    "presence": "4-8 kHz",
    "air": "8-20 kHz",
}
_EXCESS_TXT = {
    "sub": "too much sub: it booms and eats the headroom",
    "bass": "heavy lows: the mix sounds muddy down low",
    "low_mid": "mud in the low mids: it sounds dull, boxy",
    "mid": "mids up front: it sounds nasal, like a radio",
    "high_mid": "harsh upper mids: tiring on the ear",
    "presence": "sharp highs: hats/claps hurt",
    "air": "too much brightness up top: it sounds sibilant",
}
_DEFICIT_TXT = {
    "sub": "lacks sub: the kick does not push",
    "bass": "thin down low: the bass/kick lacks body",
    "low_mid": "hole in the low mids: it sounds thin",
    "mid": "hole in the mids: the sample sits far back",
    "high_mid": "lacks definition at 2-4 kHz",
    "presence": "dull: lacks presence up top",
    "air": "dark: lacks air/brightness",
}


def reference_shares(levels_db: dict[str, float]) -> dict[str, float]:
    """Normalise reference levels to shares (dB) of the total power."""
    p = {b: 10.0 ** (v / 10.0) for b, v in levels_db.items()}
    tot = sum(p.values())
    return {b: 10.0 * np.log10(v / tot) for b, v in p.items()}


def _balance(spec: dsp.Spectrogram) -> SpectralBalance:
    vals = [round(dsp.band_power_db(spec, lo, hi), 2) for lo, hi in BAND_EDGES_HZ.values()]
    return SpectralBalance(low_db=vals[0], mid_db=vals[1], high_db=vals[2])


def _detail(spec: dsp.Spectrogram) -> dict[str, float]:
    return {b: float(np.mean(spec.band(lo, hi))) for b, (lo, hi) in DETAIL_BAND_EDGES_HZ.items()}


def measure_spectral(ctx: RenderContext) -> tuple[SpectralReport, list[Alarm]]:
    tl = ctx.timeline
    ref = ctx.config.reference
    mix_spec = ctx.spec("mix", fine=True)
    mix_detail = _detail(mix_spec)
    total = sum(mix_detail.values())
    alarms: list[Alarm] = []
    tracks_bal: dict[str, SpectralBalance] = {}
    tracks_detail: dict[str, dict[str, float]] = {}
    for tid in ctx.stems:
        spec = ctx.spec(tid, fine=True)
        tracks_bal[tid] = _balance(spec)
        tracks_detail[tid] = {b: float(dsp.power_db(v)) for b, v in _detail(spec).items()}
    report = SpectralReport(
        mix=_balance(mix_spec),
        tracks=tracks_bal,
        tracks_detail_db={
            t: {b: round(v, 2) for b, v in d.items()} for t, d in tracks_detail.items()
        },
        reference=ref,
    )
    if total <= 1e-14:  # silence: nothing to compare
        return report, alarms
    shares = {b: float(dsp.power_db(v / total)) for b, v in mix_detail.items()}
    ref_shares = reference_shares(ref.levels_db)
    dev = {b: shares[b] - ref_shares[b] for b in shares}
    report.mix_detail_db = {b: round(v, 2) for b, v in shares.items()}
    report.deviation_db = {b: round(v, 2) for b, v in dev.items()}

    # one alarm per band beyond tolerance, worst first, max 3 (they correlate)
    offenders = sorted(
        (b for b in dev if abs(dev[b]) > ref.tolerance_db.get(b, 6.0)),
        key=lambda b: -abs(dev[b]) / ref.tolerance_db.get(b, 6.0),
    )[:3]
    for band in offenders:
        d = dev[band]
        tol = ref.tolerance_db.get(band, 6.0)
        excess = d > 0
        culprit = _culprit(tracks_detail, band) if tracks_detail else None
        message, fix, automated = _advice(ctx, band, excess, culprit, d)
        sev = "error" if abs(d) > 2 * tol else "warn"
        if automated:
            sev = "info"
        who = f" (mostly `{culprit}`)" if culprit and excess else ""
        alarms.append(
            make_alarm(
                tl,
                f"spectral_{band}_{'excess' if excess else 'deficit'}",
                sev,
                f"{_BAND_HZ_TXT[band]}: {d:+.0f} dB vs reference '{ref.name}' — "
                f"{(_EXCESS_TXT if excess else _DEFICIT_TXT)[band]}{who}.{message}",
                track=culprit if excess else None,
                value=d,
                threshold=tol if excess else -tol,
                unit="dB",
                fix=fix,
            )
        )
    return report, alarms


def _culprit(tracks_detail: dict[str, dict[str, float]], band: str) -> str | None:
    best = max(tracks_detail.items(), key=lambda kv: kv[1][band], default=None)
    if best is None or best[1][band] <= dsp.FLOOR_DB + 1:
        return None
    return best[0]


def _advice(
    ctx: RenderContext, band: str, excess: bool, culprit: str | None, d: float
) -> tuple[str, str, bool]:
    """(extra message, fix, caused-by-automation) for a band deviation."""
    song = ctx.song
    amount = max(2, int(round(abs(d) / 2)))
    track = ctx.track(culprit) if culprit else None
    samples = [t for t in song.tracks if t.clips is not None and not t.mute]
    automated = False
    extra = ""
    if band in ("presence", "air", "high_mid") and not excess:
        # dark: a closed low-pass is the usual cause; filter sweeps are on purpose
        for t in samples or song.tracks:
            lp = lp_path(t)
            if lp:
                path, hz = lp
                automated = is_automated(song, path)
                if automated:
                    extra = (
                        " There is an automated low-pass sweep: if it is on purpose, ignore this."
                    )
                    return extra, f"check the automation of `{path}`.", True
                return extra, f"raise `{path}` (now {hz:g}) to ~16000.", False
        return extra, "raise the `gain_db` of the hats/clap or the sample by a few dB.", False
    if track is None:
        return extra, "adjust the tracks' `gain_db`.", automated
    if excess and band in ("sub", "bass", "low_mid"):
        if track.clips is not None:
            to = {"sub": 60, "bass": 150, "low_mid": 250}[band]
            return (
                extra,
                hp_fix(track, to) + f" or lower `tracks.{track.id}.gain_db` by {amount} dB.",
                False,
            )
        return (
            extra,
            f"lower `tracks.{track.id}.gain_db` (now {track.gain_db:g}) by {amount} dB.",
            False,
        )
    if excess:
        lp = lp_path(track)
        if lp and band in ("presence", "air"):
            return (
                extra,
                f"lower `{lp[0]}` (now {lp[1]:g}) or the `gain_db` of `{track.id}`.",
                False,
            )
        return (
            extra,
            f"lower `tracks.{track.id}.gain_db` (now {track.gain_db:g}) by {amount} dB.",
            False,
        )
    # deficits in the low/mid region
    if band in ("sub", "bass"):
        basses = [t for t in song.tracks if t.instrument is not None and not t.mute]
        if basses:
            b = basses[0]
            return (
                extra,
                f"raise `tracks.{b.id}.gain_db` (now {b.gain_db:g}) by {amount} dB.",
                False,
            )
    elif samples:  # mids: the sample is what carries them in this genre
        smp = samples[0]
        hp = find_fx(smp, HighpassFx)
        if band == "low_mid" and hp and hp[1].cutoff_hz > 200:
            path = fx_param_path(smp, hp[0], "cutoff_hz")
            return extra, f"lower `{path}` (now {hp[1].cutoff_hz:g}) to ~150.", False
        return (
            extra,
            f"raise `tracks.{smp.id}.gain_db` (now {smp.gain_db:g}) by {amount} dB.",
            False,
        )
    return (
        extra,
        f"raise `tracks.{track.id}.gain_db` (now {track.gain_db:g}) by {amount} dB.",
        False,
    )
