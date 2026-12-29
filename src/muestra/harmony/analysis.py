"""Chords per bar and the bass line of a stretch of audio on a known beat grid."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from ..ears import dsp
from .chords import NO_CHORD, Chord, read_chord
from .pitch import HeardNote, PitchTrack, track_f0, track_notes

__all__ = ["BarChords", "Harmony", "bass_pitch_class", "read_harmony"]

_MIN_TUNING_STRENGTH = 0.3
_MIN_HALF_BAR_S = 0.5
_HALF_CONFIDENCE = 0.5
_WHOLE_UNSURE = 0.4
_OWN_LOW_HZ = 220.0


def _triad(chord: Chord) -> tuple[int | None, bool]:
    minor = chord.quality.startswith("m") and not chord.quality.startswith("maj")
    return chord.root, minor


@dataclass
class BarChords:
    bar: int  # 1-based inside the analysed stretch
    start_s: float
    end_s: float
    chords: list[tuple[float, Chord]]  # (1-based beat in the bar, chord)


@dataclass
class Harmony:
    bars: list[BarChords]
    key: tuple[int, str, float] | None  # tonic pitch class, mode, confidence
    tuning_cents: float | None
    bass: PitchTrack | None = None
    bass_notes: list[HeardNote] = field(default_factory=list)

    def chord_at(self, t_s: float) -> Chord:
        for bar in self.bars:
            if bar.start_s <= t_s < bar.end_s:
                span = bar.end_s - bar.start_s
                beats = len(bar.chords) and max(b for b, _ in bar.chords)
                chosen = bar.chords[0][1] if bar.chords else NO_CHORD
                if len(bar.chords) > 1 and beats:
                    half = bar.start_s + span / 2.0
                    chosen = bar.chords[1][1] if t_s >= half else bar.chords[0][1]
                return chosen
        return NO_CHORD


def bass_pitch_class(
    track: PitchTrack | None, start_s: float, end_s: float, tuning_cents: float = 0.0
) -> int | None:
    """Pitch class the bass holds longest inside a window (None: no bass there)."""
    if track is None or track.times_s.size == 0:
        return None
    inside = (track.times_s >= start_s) & (track.times_s < end_s) & track.voiced()
    if inside.sum() < 3:
        return None
    classes = np.round(track.midi[inside] - tuning_cents / 100.0).astype(int) % 12
    counts = np.bincount(classes, minlength=12)
    return int(np.argmax(counts))


def read_harmony(
    tonal: np.ndarray | None,
    sr: int,
    bars_s: list[tuple[float, float]],
    *,
    bass: np.ndarray | None = None,
    beats_per_bar: int = 4,
    bass_silence_db: float = -45.0,
    on_progress: Callable[[float], None] | None = None,
) -> Harmony:
    """Chords of ``tonal`` in each ``bars_s`` window (seconds into the arrays) and
    the notes of ``bass``. Either signal may be missing. ``bass_silence_db``: how far
    under its loudest moment the bass still counts as playing (raise it for a bass
    taken from a full mix, where other instruments leak in between its notes)."""
    track = (
        track_f0(bass, sr, silence_db=bass_silence_db)
        if bass is not None and np.any(bass)
        else None
    )
    low = track  # what names the chords: the bass given, else the audio's own low end
    tuning = None
    bars: list[BarChords] = []
    key = None
    if tonal is not None and np.any(tonal):
        y = dsp.mono(tonal) if tonal.ndim > 1 else np.asarray(tonal, dtype=np.float64)
        if low is None:
            low = track_f0(dsp.lowpass(y, sr, _OWN_LOW_HZ), sr, fmax=_OWN_LOW_HZ)
        lo = max(0, int(min(s for s, _ in bars_s) * sr)) if bars_s else 0
        hi = min(y.size, int(max(e for _, e in bars_s) * sr)) if bars_s else y.size
        cents, strength = dsp.tuning_cents(y[lo:hi], sr)
        tuning = cents if cents is not None and strength >= _MIN_TUNING_STRENGTH else None
        offset = tuning or 0.0
        total = np.zeros(12)
        for i, (start, end) in enumerate(bars_s):
            a, b = max(0, int(start * sr)), min(y.size, int(end * sr))
            whole_chroma = dsp.chroma(y[a:b], sr, tuning=offset) if b > a else np.zeros(12)
            total += whole_chroma
            whole = read_chord(whole_chroma, bass_pc=bass_pitch_class(low, start, end, offset))
            chords = [(1.0, whole)]
            mid = (start + end) / 2.0
            if (end - start) / 2.0 >= _MIN_HALF_BAR_S and b > a:
                m = int(mid * sr)
                low_a = bass_pitch_class(low, start, mid, offset)
                low_b = bass_pitch_class(low, mid, end, offset)
                first = read_chord(dsp.chroma(y[a:m], sr, tuning=offset), bass_pc=low_a)
                second = read_chord(dsp.chroma(y[m:b], sr, tuning=offset), bass_pc=low_b)
                # Two chords in a bar need evidence beyond a melody note moving: the
                # lowest note changes; or, with no low end to go by, the whole bar
                # reads badly (a blend of both) while each half reads clearly.
                differ = _triad(first) != _triad(second)
                clear = min(first.confidence, second.confidence) >= _HALF_CONFIDENCE
                if low_a is not None and low_b is not None:
                    moved = low_a != low_b
                else:
                    moved = whole.confidence < _WHOLE_UNSURE
                if differ and clear and moved:
                    chords = [(1.0, first), (beats_per_bar / 2.0 + 1.0, second)]
            bars.append(BarChords(bar=i + 1, start_s=start, end_s=end, chords=chords))
            if on_progress:
                on_progress((i + 1) / len(bars_s))
        if np.any(total):
            pc, mode, _r, conf = dsp.estimate_key(total / total.sum())
            key = (pc, mode, conf)
    notes = track_notes(track) if track is not None else []
    return Harmony(bars=bars, key=key, tuning_cents=tuning, bass=track, bass_notes=notes)
