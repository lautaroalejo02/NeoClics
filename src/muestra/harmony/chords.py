"""Chords per bar from a pitch-class profile (templates, no model).

A chord template is the chroma its notes would produce through
``muestra.ears.dsp.chroma`` (each note also lights its fifth and third through
its harmonics, see ``HARMONIC_TEMPLATE``). Triads are the default reading; a
seventh is only named when its extra note is really there. The bass note, when
known, settles ties between chords that share notes (Am7 vs C6).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..ears import dsp

__all__ = [
    "Chord",
    "PITCH_NAMES",
    "QUALITIES",
    "chord_tones",
    "name_chord",
    "read_chord",
    "transpose",
]

#: usual spelling for chord roots and bass notes (flats for Eb, Ab, Bb)
PITCH_NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")

#: quality suffix -> intervals above the root
QUALITIES: dict[str, tuple[int, ...]] = {
    "": (0, 4, 7),
    "m": (0, 3, 7),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
}
_TRIAD_OF = {"7": "", "maj7": "", "m7": "m"}
_MIN_SCORE = 0.55
_BASS_MARGIN = 0.15  # how much worse a bass-rooted triad may fit and still win
_SEVENTH_SHARE = 0.7  # the 7th must carry this share of the third's and fifth's mean weight


@dataclass(frozen=True)
class Chord:
    root: int | None  # pitch class, None = no chord recognised
    quality: str
    confidence: float

    @property
    def name(self) -> str:
        return "N" if self.root is None else name_chord(self.root, self.quality)

    @property
    def tones(self) -> frozenset[int]:
        return frozenset() if self.root is None else chord_tones(self.root, self.quality)


NO_CHORD = Chord(None, "", 0.0)


def name_chord(root: int, quality: str) -> str:
    return PITCH_NAMES[root % 12] + quality


def chord_tones(root: int, quality: str) -> frozenset[int]:
    return frozenset((root + i) % 12 for i in QUALITIES[quality])


def transpose(chord: Chord, semitones: int) -> Chord:
    if chord.root is None:
        return chord
    return Chord((chord.root + semitones) % 12, chord.quality, chord.confidence)


def _template(root: int, quality: str) -> np.ndarray:
    out = np.zeros(12)
    for interval in QUALITIES[quality]:
        out += np.roll(dsp.HARMONIC_TEMPLATE, (root + interval) % 12)
    return out / out.sum()


_TEMPLATES = {(r, q): _template(r, q) for r in range(12) for q in QUALITIES}


def read_chord(chroma: np.ndarray, *, bass_pc: int | None = None) -> Chord:
    """Best chord for a 12-bin chroma (C..B). ``bass_pc`` is the pitch class of
    the bass note sounding with it, if known."""
    if not np.any(chroma):
        return NO_CHORD
    scores = {key: dsp.correlation(chroma, tpl) for key, tpl in _TEMPLATES.items()}
    triads = sorted(((s, k) for k, s in scores.items() if k[1] in ("", "m")), reverse=True)
    best_score, (root, quality) = triads[0]
    # the lowest note names the chord: a triad rooted on the bass wins over a
    # slightly better fit elsewhere (inversions, relative chords, a melody note
    # that turns D into Bm7)
    if bass_pc is not None:
        for score, (r, q) in triads:
            if r == bass_pc % 12 and best_score - score <= _BASS_MARGIN:
                best_score, root, quality = score, r, q
                break
    if best_score < _MIN_SCORE:
        return NO_CHORD
    rival = next(
        (s for s, (r, q) in triads if chord_tones(r, q) != chord_tones(root, quality)), 0.0
    )
    confidence = float(np.clip((best_score - rival) / 0.2, 0.0, 1.0))
    # the root is often doubled by the bass: judge the seventh against the third and fifth
    upper = [(root + i) % 12 for i in QUALITIES[quality][1:]]
    triad_weight = float(np.mean([chroma[p] for p in upper]))
    for seventh, base in _TRIAD_OF.items():
        if base != quality:
            continue
        extra = (root + QUALITIES[seventh][3]) % 12
        if chroma[extra] >= _SEVENTH_SHARE * triad_weight and scores[(root, seventh)] >= best_score:
            quality, best_score = seventh, scores[(root, seventh)]
    return Chord(root, quality, round(confidence, 3))
