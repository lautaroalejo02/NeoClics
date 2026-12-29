"""Chord reading from synthetic chords, and bar-by-bar harmony."""

import numpy as np
import pytest

from muestra.ears import dsp
from muestra.harmony.analysis import read_harmony
from muestra.harmony.chords import PITCH_NAMES, QUALITIES, read_chord, transpose

from .test_pitch import SR, tone

EP = (1.0, 0.6, 0.45, 0.3, 0.25, 0.2, 0.15, 0.12)


def chord(root: int, quality: str, seconds: float = 2.0, bass: bool = False):
    y = sum(tone(60 + (root + i) % 12, seconds, EP) for i in QUALITIES[quality])
    if bass:
        y = y + 1.5 * tone(36 + root % 12, seconds)
    return y / 3.0


@pytest.mark.parametrize("quality", list(QUALITIES))
def test_every_root_and_quality_with_its_bass(quality):
    for root in range(12):
        y = chord(root, quality, bass=True)
        got = read_chord(dsp.chroma(y, SR), bass_pc=root)
        assert got.name == PITCH_NAMES[root] + quality, (root, quality)


@pytest.mark.parametrize("quality", ["", "m"])
def test_triads_without_any_bass(quality):
    for root in range(12):
        got = read_chord(dsp.chroma(chord(root, quality), SR))
        assert got.name == PITCH_NAMES[root] + quality
        assert got.confidence >= 0.5


def test_bass_names_the_chord():
    # A C E G is Am7 over an A and C (with a sixth) over a C
    y = chord(9, "m7")
    assert read_chord(dsp.chroma(y, SR), bass_pc=9).name == "Am7"
    assert read_chord(dsp.chroma(y, SR), bass_pc=0).root == 0


def test_silence_and_noise_are_no_chord():
    assert read_chord(np.zeros(12)).name == "N"
    rng = np.random.default_rng(5)
    got = read_chord(dsp.chroma(0.2 * rng.normal(size=2 * SR), SR))
    assert got.root is None or got.confidence < 0.3


def test_transpose():
    assert transpose(read_chord(dsp.chroma(chord(9, ""), SR)), 1).name == "Bb"
    assert transpose(read_chord(np.zeros(12)), 3).name == "N"


def test_progression_bar_by_bar_with_a_bass_line():
    bars = [(2, "m"), (7, ""), (0, ""), (0, "")]  # Dm G C C
    y = np.concatenate([chord(r, q) for r, q in bars])
    bass = np.concatenate([tone(36 + r, 2.0) for r, _ in bars])
    spans = [(i * 2.0, (i + 1) * 2.0) for i in range(4)]
    h = read_harmony(y, SR, spans, bass=bass)
    assert [b.chords[0][1].name for b in h.bars] == ["Dm", "G", "C", "C"]
    assert all(len(b.chords) == 1 for b in h.bars)
    # the two C bars are one held note for the tracker
    assert [n.pitch % 12 for n in h.bass_notes] == [2, 7, 0]
    assert h.key is not None
    assert h.chord_at(2.5).name == "G" and h.chord_at(99.0).name == "N"


def test_two_chords_in_one_bar():
    y = np.concatenate([chord(2, "m", 1.0, bass=True), chord(7, "", 1.0, bass=True)])
    h = read_harmony(y, SR, [(0.0, 2.0)])
    assert [(beat, c.name) for beat, c in h.bars[0].chords] == [(1.0, "Dm"), (3.0, "G")]
    assert h.chord_at(0.4).name == "Dm" and h.chord_at(1.6).name == "G"


def test_detuned_record_is_read_through_its_tuning():
    y = sum(tone(60 + i + 0.35, 2.0, EP) for i in (0, 4, 7)) / 3.0  # C major, +35 cents
    h = read_harmony(y, SR, [(0.0, 2.0)])
    assert h.bars[0].chords[0][1].name == "C"
    assert abs(h.tuning_cents - 35.0) < 5.0
