"""Loudness, true peak, clipping and master dynamics (spec 10, bullet 1)."""

from __future__ import annotations

import numpy as np

from ..schemas.metrics import Alarm, Loudness
from . import dsp
from .alarms import make_alarm
from .context import RenderContext

__all__ = ["measure_loudness"]


def _clip_times(x: np.ndarray, sr: int, threshold: float = 0.9999) -> list[float]:
    hot = np.any(np.abs(x) >= threshold, axis=1)
    idx = np.flatnonzero(hot)
    if idx.size == 0:
        return []
    starts = idx[np.concatenate([[True], np.diff(idx) > int(0.05 * sr)])]
    return [float(i) / sr for i in starts]


def measure_loudness(ctx: RenderContext) -> tuple[Loudness, list[Alarm]]:
    th = ctx.config.thresholds
    tl = ctx.timeline
    x, sr = ctx.mix, ctx.sr
    power = dsp.weighted_power(x, sr)
    integrated = dsp.integrated_loudness(x, sr, power=power)
    st = dsp.short_term_loudness(x, sr, power=power)
    lra = dsp.loudness_range(st)
    tp_lin = dsp.true_peak(x, sr)
    tp = dsp.db(tp_lin)
    sp = dsp.db(float(np.max(np.abs(x))) if x.size else 0.0)
    rms = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
    crest = sp - dsp.db(rms) if rms > 0 else None
    total, in_runs = dsp.clipped_samples(x)
    target = ctx.song.master.target_lufs
    silent = integrated <= -70.0
    delta = None if target is None or silent else integrated - target
    plr = None if silent else tp - integrated
    alarms: list[Alarm] = []
    target_txt = f"{target:g}" if target is not None else "not set"

    if silent:
        alarms.append(
            make_alarm(
                tl,
                "mix_silent",
                "error",
                "The mix is silent (or nearly): there is nothing to hear.",
                value=integrated,
                threshold=-70.0,
                unit="LUFS",
                fix="Check the tracks' `mute`/`gain_db` and that the clips fall inside "
                "`range_bars`.",
            )
        )
    if in_runs >= th.clip_run_error:
        times = _clip_times(x, sr)
        alarms.append(
            make_alarm(
                tl,
                "clipping",
                "error",
                f"The master clips: {in_runs} samples clipped at 0 dBFS; "
                "it sounds like distortion on the hits.",
                at_s=times[0] if times else None,
                where=times,
                value=in_runs,
                threshold=th.clip_run_error,
                unit="samples",
                count=len(times) or None,
                fix=f"lower `master.target_lufs` (now {target_txt}) by 2-3 dB or put "
                "`{type: limiter, ceiling_db: -1.0}` at the end of `master.fx`.",
            )
        )
    elif tp > th.true_peak_warn_dbtp:
        alarms.append(
            make_alarm(
                tl,
                "true_peak_hot",
                "warn",
                f"The true peak reaches {tp:+.1f} dBTP: it may distort when converted to "
                "mp3/streaming.",
                value=tp,
                threshold=th.true_peak_warn_dbtp,
                unit="dBTP",
                fix="put `{type: limiter, ceiling_db: -1.0}` at the end of `master.fx` or "
                f"lower `master.target_lufs` (now {target_txt}) by 1 dB.",
            )
        )
    if delta is not None and abs(delta) > th.target_warn_lu:
        sev = "error" if abs(delta) > th.target_error_lu else "warn"
        if delta < 0 and plr is not None and plr < th.plr_warn_db + 1.0:
            why = "the limiter is already maxed out and won't let it get louder"
            fix = f"lower `master.target_lufs` to {round(integrated):g} (what the master delivers)."
        elif delta < 0:
            # With target_lufs the renderer normalises AFTER master.gain_db, so that
            # gain cancels out (skill finding 1). The true-peak safety limiter caps the
            # gain when a few peaks (kick/clap) sit far above the rest. Measured on the
            # WP11 demo loop (-12.96 LUFS, target -10): master.gain_db +6 -> -12.96
            # (no change); drums -6 dB -> -11.34; sample +6 / bass +3 -> -12.05;
            # target -13 -> -14.39 (docs/ears.md).
            why = "the safety limiter clipped the peaks (kick/clap far above the rest)"
            drums = [t.id for t in ctx.song.tracks if t.pattern is not None and not t.mute]
            lower = (
                " or ".join(f"`tracks.{d}.gain_db`" for d in drums[:2])
                if drums
                else "the drums' `gain_db`"
            )
            fix = (
                f"lower {lower} by about 6 dB (the peaks drop and the render normalises the "
                "rest toward the target), or raise the `gain_db` of the tracks that sound quiet; "
                f"or accept less volume: `master.target_lufs: {round(integrated):g}`. "
                "`master.gain_db` does not help: the render normalises afterwards."
            )
        else:
            why = "it sounds louder than requested"
            fix = (
                f"the render normalises toward `master.target_lufs` (now {target_txt}) after "
                "`master.gain_db`: check the `master.fx` effects that add level after "
                "compressing, or raise the target if that is what you want."
            )
        alarms.append(
            make_alarm(
                tl,
                "loudness_off_target",
                sev,
                f"The mix measures {integrated:.1f} LUFS against a target of {target:g}: {why}.",
                value=delta,
                threshold=th.target_warn_lu,
                unit="LU",
                fix=fix,
            )
        )
    if plr is not None and plr < th.plr_warn_db:
        sev = "error" if plr < th.plr_error_db else "warn"
        alarms.append(
            make_alarm(
                tl,
                "over_compressed",
                sev,
                f"The master is squashed (peak/loudness {plr:.1f} dB): the kick loses "
                "punch and the sidechain is less noticeable.",
                value=plr,
                threshold=th.plr_warn_db,
                unit="dB",
                fix=f"lower `master.target_lufs` (now {target_txt}) by 2 dB or the `ratio` "
                "of the `master.fx` compressor.",
            )
        )
    if target is None and not silent:
        alarms.append(
            make_alarm(
                tl,
                "no_loudness_target",
                "info",
                f"No `master.target_lufs` is set; the mix measures {integrated:.1f} LUFS "
                "(future funk usually sits between -10 and -8).",
                value=integrated,
                unit="LUFS",
                fix="add `master.target_lufs: -10`.",
            )
        )
    loud = Loudness(
        integrated_lufs=round(integrated, 2),
        true_peak_dbtp=round(tp, 2),
        clipping=in_runs >= th.clip_run_error,
        clipped_samples=total,
        sample_peak_dbfs=round(sp, 2),
        short_term_max_lufs=round(float(np.max(st)), 2) if st.size else None,
        lra_lu=None if lra is None else round(lra, 2),
        target_lufs=target,
        target_delta_lu=None if delta is None else round(delta, 2),
        plr_db=None if plr is None else round(plr, 2),
        crest_factor_db=None if crest is None else round(crest, 2),
    )
    return loud, alarms
