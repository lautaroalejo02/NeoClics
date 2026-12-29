"""What is actually heard, bar by bar: the sample's chords and the bass's notes.

The loop-averaged checks in ``tonal`` cannot see a clash that lasts one bar,
nor tell the agent WHY a bass clashes. This adds three things:

* the chords of every sample track per bar (``muestra.harmony``);
* the bass as it sounds: an instrument bass is checked against its written
  notes with a pitch tracker (a transposed or detuned preset shows up here),
  an audio bass gets its notes from the tracker;
* bass notes that are wrong for the chord under them (minor second, tritone,
  minor sixth or major seventh above the root, or the wrong third), with the bars.
"""

from __future__ import annotations

from collections import Counter

import numpy as np

from ..harmony.analysis import Harmony, read_harmony
from ..harmony.chords import PITCH_NAMES
from ..harmony.pitch import PitchTrack, median_midi, track_f0, track_notes
from ..schemas.metrics import (
    Alarm,
    BarChords,
    BassChordClash,
    BassHeard,
    ChordAt,
    TonalReport,
    TrackChords,
)
from ..schemas.song import BEATS_PER_BAR
from .alarms import bass_tracks, make_alarm
from .context import RenderContext

__all__ = ["measure_heard"]

_MIN_NOTE_S = 0.08
_WRONG_OVER_ROOT = (1, 6, 8, 11)  # minor second, tritone, minor sixth, major seventh


def _bars(ctx: RenderContext) -> list[tuple[int, float, float]]:
    tl = ctx.timeline
    out = []
    for bar in range(tl.start_bar, tl.end_bar):
        start = tl.to_s((bar - 1) * BEATS_PER_BAR)
        end = min(tl.to_s(bar * BEATS_PER_BAR), ctx.duration_s)
        if end - start > 0.25:
            out.append((bar, max(0.0, start), end))
    return out


def _pattern(cells: list[str]) -> tuple[str, int | None]:
    """Shortest repeating pattern of per-bar cells."""
    n = len(cells)
    for period in (1, 2, 4, 8, 16):
        if period < n and all(cells[i] == cells[i % period] for i in range(n)):
            return "| " + " | ".join(cells[:period]) + " |", period
    shown = cells[:16]
    more = " ..." if n > 16 else ""
    return "| " + " | ".join(shown) + " |" + more, None


def _wrong_for(chord, pitch_class: int) -> bool:
    if chord.root is None or pitch_class in chord.tones:
        return False
    interval = (pitch_class - chord.root) % 12
    if interval in _WRONG_OVER_ROOT:
        return True
    minor = chord.quality.startswith("m") and not chord.quality.startswith("maj")
    return interval == (4 if minor else 3)


#: stems of a record that carry its chords; a drums, vocals or bass stem does not
_HARMONIC_STEMS = ("other", "mix")


def _carries_chords(ctx: RenderContext, track) -> bool:
    """False for a track whose chops are all drums, vocals or bass stems: there is no
    chord to read in a lone voice or a drum kit, only noise that looks like one."""
    stems = {c.id: c.stem for c in ctx.song.chops}
    cut = [stems[clip.chop] for clip in track.clips if clip.chop in stems]
    return not cut or any(stem in _HARMONIC_STEMS for stem in cut)


def _sources(ctx: RenderContext, track_id: str) -> set[str]:
    track = ctx.track(track_id)
    chops = {c.id: c.source for c in ctx.song.chops}
    return (
        {chops[clip.chop] for clip in (track.clips or []) if clip.chop in chops} if track else set()
    )


def _same_record(ctx: RenderContext, bass_id: str, sample_id: str) -> bool:
    """A bass cut from the same record as the chords is that record's own bass line:
    its passing and ghost notes are the player's, not an arrangement mistake."""
    bass = _sources(ctx, bass_id)
    return bool(bass) and bass <= _sources(ctx, sample_id)


def _sample_chords(ctx: RenderContext, bars) -> dict[str, Harmony]:
    out: dict[str, Harmony] = {}
    for track in ctx.song.tracks:
        if track.clips is None or track.mute or track.id not in ctx.stems:
            continue
        if track.id in bass_tracks(ctx) or not _carries_chords(ctx, track):
            continue
        y = ctx.mono(track.id)
        if float(np.max(np.abs(y))) < 1e-4:
            continue
        lo, hi = ctx.timeline.window_s(track)
        spans = [(s, e) for _bar, s, e in bars if s >= lo - 1e-6 and e <= hi + 1e-6]
        if spans:
            out[track.id] = read_harmony(y, ctx.sr, spans)
    return out


def measure_heard(ctx: RenderContext, report: TonalReport, alarms: list[Alarm]) -> None:
    th = ctx.config.thresholds
    tl = ctx.timeline
    bars = _bars(ctx)
    if not bars:
        return
    bar_at = {round(s, 6): bar for bar, s, _e in bars}
    harmonies = _sample_chords(ctx, bars)
    for tid, harmony in harmonies.items():
        rows = [
            BarChords(
                bar=bar_at[round(b.start_s, 6)],
                chords=[
                    ChordAt(beat=beat, chord=c.name, confidence=c.confidence)
                    for beat, c in b.chords
                ],
            )
            for b in harmony.bars
        ]
        progression, period = _pattern([" ".join(c.chord for c in r.chords) for r in rows])
        report.chords.append(
            TrackChords(track=tid, progression=progression, repeats_every_bars=period, bars=rows)
        )

    # --- the bass as it sounds ---------------------------------------------
    bass_notes: dict[str, list[tuple[float, float, int]]] = {}  # track -> (t, dur, midi)
    for tid in bass_tracks(ctx):
        track = ctx.track(tid)
        y = ctx.mono(tid)
        if track is None or float(np.max(np.abs(y))) < 1e-4:
            continue
        pitch = track_f0(y, ctx.sr)
        if track.instrument is not None:
            written = [
                (n.t, n.dur_s or 0.0, int(n.pitch))
                for n in tl.notes(tid)
                if n.pitch is not None and (n.dur_s or 0.0) >= _MIN_NOTE_S
            ]
            if not written:
                continue
            bass_notes[tid] = written
            report.bass_heard.append(_check_written(ctx, tid, written, pitch, alarms))
        else:
            heard = [
                (n.start_s, n.end_s - n.start_s, n.pitch)
                for n in track_notes(pitch)
                if n.end_s - n.start_s >= _MIN_NOTE_S and 0 <= n.pitch <= 127
            ]
            if not heard:
                continue
            bass_notes[tid] = heard
            cents = [n.cents for n in track_notes(pitch)]
            report.bass_heard.append(
                BassHeard(
                    track=tid,
                    source="heard",
                    notes=_distinct(heard),
                    notes_checked=len(heard),
                    cents=round(float(np.median(cents)), 1) if cents else None,
                )
            )

    # --- bass notes against the chord under them ---------------------------
    explained = set()
    for alarm in alarms:
        if alarm.code == "bass_sample_clash" and alarm.track in bass_notes:
            explained.add(alarm.track)
            chords = next((c for c in report.chords), None)
            if chords is not None:
                alarm.message = (
                    alarm.message.rstrip(".")
                    + f". The sample plays {chords.progression} and the bass plays "
                    + ", ".join(_distinct(bass_notes[alarm.track], octaves=False))
                    + "."
                )
    for bass_id, notes in bass_notes.items():
        for sample_id, harmony in harmonies.items():
            if _same_record(ctx, bass_id, sample_id):
                continue
            total = 0.0
            wrong = 0.0
            where: list[float] = []
            hit_bars: list[int] = []
            examples: list[str] = []
            for t, dur, midi in notes:
                chord = harmony.chord_at(t + min(dur, 0.05))
                if chord.root is None or chord.confidence < th.chord_min_confidence:
                    continue
                total += dur
                if _wrong_for(chord, midi % 12):
                    wrong += dur
                    bar, _beat = tl.where(t)
                    where.append(t)
                    if bar not in hit_bars:
                        hit_bars.append(bar)
                    text = f"{PITCH_NAMES[midi % 12]} over {chord.name} (bar {bar})"
                    if len(examples) < 4 and not any(
                        e.split(" (")[0] == text.split(" (")[0] for e in examples
                    ):
                        examples.append(text)
            if total <= 0 or not hit_bars:
                continue
            share = wrong / total
            report.bass_vs_chords.append(
                BassChordClash(
                    bass_track=bass_id,
                    sample_track=sample_id,
                    bars=hit_bars,
                    share=round(share, 3),
                    examples=examples,
                )
            )
            if share < th.bass_chord_clash_share or bass_id in explained:
                continue
            alarms.append(
                make_alarm(
                    tl,
                    "bass_chord_clash",
                    "warn",
                    f"The bass (`{bass_id}`) plays notes that are wrong for the chord of "
                    f"`{sample_id}` under them: {'; '.join(examples)}.",
                    at_s=where[0],
                    where=where,
                    track=bass_id,
                    value=share,
                    threshold=th.bass_chord_clash_share,
                    unit="share",
                    count=len(where),
                    fix=f"move those notes of `tracks.{bass_id}` to a chord note (root, third "
                    f"or fifth of the chord in that bar; `tonal.chords` lists them).",
                )
            )


def _distinct(notes: list[tuple[float, float, int]], octaves: bool = True) -> list[str]:
    seen: list[str] = []
    for _t, _dur, midi in notes:
        name = PITCH_NAMES[midi % 12] + (str(midi // 12 - 1) if octaves else "")
        if name not in seen:
            seen.append(name)
    return seen[:12]


def _check_written(
    ctx: RenderContext,
    tid: str,
    written: list[tuple[float, float, int]],
    pitch: PitchTrack,
    alarms: list[Alarm],
) -> BassHeard:
    th = ctx.config.thresholds
    offsets: list[int] = []
    octaves: list[int] = []
    cents: list[float] = []
    for t, dur, midi in written:
        heard, share = median_midi(pitch, t + min(0.03, dur / 4), t + dur * 0.9)
        if heard is None or share < 0.5:
            continue
        diff = heard - midi
        nearest = int(round(diff))
        folded = (nearest + 6) % 12 - 6
        offsets.append(folded)
        octaves.append(int(round((nearest - folded) / 12)))
        cents.append((diff - nearest) * 100.0)
    out = BassHeard(
        track=tid, source="written", notes=_distinct(written), notes_checked=len(offsets)
    )
    if len(offsets) < 3:
        return out
    offset, n = Counter(offsets).most_common(1)[0]
    out.semitone_offset = offset
    out.octave_offset = Counter(octaves).most_common(1)[0][0]
    out.cents = round(float(np.median(cents)), 1)
    if offset != 0 and n / len(offsets) >= th.bass_pitch_off_share:
        alarms.append(
            make_alarm(
                ctx.timeline,
                "bass_pitch_off",
                "warn",
                f"`{tid}` sounds {abs(offset)} semitone{'s' if abs(offset) > 1 else ''} "
                f"{'above' if offset > 0 else 'below'} its written notes ({n} of "
                f"{len(offsets)} notes measured): the instrument is transposed.",
                track=tid,
                value=offset,
                threshold=0,
                unit="semitones",
                fix=f"transpose the notes of `tracks.{tid}` by {-offset:+d} semitones, or fix "
                "the preset's transpose/tuning.",
            )
        )
    elif abs(out.cents) > th.detune_warn_cents:
        alarms.append(
            make_alarm(
                ctx.timeline,
                "bass_detuned",
                "warn",
                f"`{tid}` sounds {out.cents:+.0f} cents from its written notes (measured on "
                f"{len(offsets)} notes): it will beat against in-tune parts.",
                track=tid,
                value=out.cents,
                threshold=th.detune_warn_cents,
                unit="cents",
                fix="check the preset's fine tuning (or its sample's root note).",
            )
        )
    return out
