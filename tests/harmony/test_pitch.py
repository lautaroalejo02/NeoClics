"""YIN pitch tracker on synthetic bass tones (known frequency, known tuning)."""

import numpy as np
import pytest

from muestra.harmony.pitch import median_midi, track_f0, track_notes

SR = 48000


def tone(midi: float, seconds: float, harmonics=(1.0, 0.5, 0.33, 0.25, 0.2), sr: int = SR):
    t = np.arange(int(seconds * sr)) / sr
    hz = 440.0 * 2.0 ** ((midi - 69) / 12.0)
    y = sum(a * np.sin(2 * np.pi * hz * (k + 1) * t) for k, a in enumerate(harmonics))
    fade = np.minimum(1.0, np.minimum(t, seconds - t) / 0.005)
    return 0.3 * y * fade


@pytest.mark.parametrize("midi", [28, 33, 39, 46, 51, 58])  # E1 .. Bb3
def test_note_and_cents(midi):
    for cents in (0.0, 30.0, -40.0):
        track = track_f0(tone(midi + cents / 100.0, 0.6), SR)
        heard, voiced = median_midi(track, 0.05, 0.55)
        assert voiced > 0.9
        assert round(heard) == midi + (1 if cents > 50 else 0)
        assert abs((heard - midi) * 100.0 - cents) < 3.0


def test_weak_fundamental_is_still_the_note():
    # a bass through a highpass: the fundamental is 20 dB under its harmonics
    track = track_f0(tone(31, 0.6, harmonics=(0.1, 1.0, 0.8, 0.5)), SR)
    heard, _ = median_midi(track, 0.05, 0.55)
    assert round(heard) % 12 == 31 % 12


def test_other_sample_rates():
    for sr in (24000, 44100):
        track = track_f0(tone(40, 0.6, sr=sr), sr)
        heard, _ = median_midi(track, 0.05, 0.55)
        assert abs(heard - 40) < 0.03


def test_silence_and_noise_are_unvoiced():
    assert not track_f0(np.zeros(SR), SR).voiced().any()
    rng = np.random.default_rng(3)
    noise = track_f0(0.2 * rng.normal(size=SR), SR)
    assert noise.voiced().mean() < 0.05


def test_too_short_returns_empty():
    assert track_f0(np.zeros(100), SR).times_s.size == 0


def test_notes_of_a_line():
    line = [(39, 0.24), (51, 0.12), (46, 0.24), (44, 0.24), (43, 0.24)]
    gap = np.zeros(int(0.12 * SR))
    y = np.concatenate([np.concatenate([tone(m, d), gap]) for m, d in line])
    notes = track_notes(track_f0(y, SR))
    assert [n.pitch for n in notes] == [m for m, _ in line]
    starts = np.cumsum([0.0] + [d + 0.12 for _, d in line[:-1]])
    for note, start, (_, dur) in zip(notes, starts, line, strict=True):
        assert abs(note.start_s - start) < 0.04
        assert abs((note.end_s - note.start_s) - dur) < 0.06
        assert abs(note.cents) < 3.0


def test_slide_between_two_notes_is_two_notes():
    y = np.concatenate([tone(40, 0.3), tone(43, 0.3)])
    assert [n.pitch for n in track_notes(track_f0(y, SR))] == [40, 43]
