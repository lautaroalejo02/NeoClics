"""Monophonic pitch tracking for bass lines (YIN, numpy only).

The signal is decimated to ~8 kHz (a bass fundamental lives under 400 Hz), then
each 10 ms frame gets the classic YIN treatment: difference function, cumulative
mean normalisation, first dip under the threshold, parabolic refinement.
``track_notes`` turns the frame track into notes.

Reference: de Cheveigné & Kawahara, "YIN, a fundamental frequency estimator for
speech and music", JASA 2002.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import resample_poly

__all__ = ["HeardNote", "PitchTrack", "track_f0", "track_notes", "median_midi"]

_TARGET_SR = 8000
_HOP_S = 0.010
_WINDOW_S = 0.064
_THRESHOLD = 0.15
_FLOOR_DB = -90.0  # digital silence is never a note


@dataclass
class PitchTrack:
    """Frame-wise pitch: ``midi`` is NaN where the frame is unvoiced."""

    times_s: np.ndarray
    midi: np.ndarray
    confidence: np.ndarray

    def voiced(self) -> np.ndarray:
        return np.isfinite(self.midi)


@dataclass
class HeardNote:
    start_s: float
    end_s: float
    midi: float  # median pitch of the note, fractional
    confidence: float

    @property
    def pitch(self) -> int:
        return int(round(self.midi))

    @property
    def cents(self) -> float:
        return (self.midi - round(self.midi)) * 100.0


def track_f0(
    y: np.ndarray,
    sr: int,
    *,
    fmin: float = 28.0,
    fmax: float = 400.0,
    min_confidence: float = 0.6,
    silence_db: float = -45.0,
) -> PitchTrack:
    """Pitch of a monophonic signal every 10 ms.

    A frame is voiced when YIN's periodicity (1 - normalised difference at the
    chosen lag) reaches ``min_confidence`` and its level is within ``silence_db``
    of the loudest frame.
    """
    y = np.asarray(y, dtype=np.float64)
    if y.ndim > 1:
        y = y.mean(axis=1)
    step = max(1, int(round(sr / _TARGET_SR)))
    x = resample_poly(y, 1, step) if step > 1 else y
    fs = sr / step
    hop = max(1, int(round(_HOP_S * fs)))
    window = int(round(_WINDOW_S * fs))
    tau_max = int(np.ceil(fs / fmin)) + 2
    tau_min = max(2, int(np.floor(fs / fmax)))
    size = window + tau_max
    empty = PitchTrack(np.empty(0), np.empty(0), np.empty(0))
    if x.size < size + hop:
        return empty
    n_frames = 1 + (x.size - size) // hop
    idx = np.arange(size)[None, :] + hop * np.arange(n_frames)[:, None]
    frames = x[idx]
    nfft = 1 << int(np.ceil(np.log2(size + window)))
    head = frames[:, :window]
    spec = np.conj(np.fft.rfft(head, nfft, axis=1)) * np.fft.rfft(frames, nfft, axis=1)
    cross = np.fft.irfft(spec, nfft, axis=1)[:, : tau_max + 1]  # sum_j x[j] x[j+tau]
    energy = np.cumsum(frames**2, axis=1)
    energy = np.concatenate([np.zeros((n_frames, 1)), energy], axis=1)
    taus = np.arange(tau_max + 1)
    e_tau = energy[:, taus + window] - energy[:, taus]  # sum_j x[j+tau]^2
    diff = np.maximum(e_tau[:, :1] + e_tau - 2.0 * cross, 0.0)
    running = np.cumsum(diff[:, 1:], axis=1) / np.arange(1, tau_max + 1)[None, :]
    cmnd = np.ones_like(diff)
    cmnd[:, 1:] = diff[:, 1:] / np.maximum(running, 1e-20)

    level = 10.0 * np.log10(np.maximum(e_tau[:, 0] / window, 1e-20))
    loud = (level >= float(level.max()) + silence_db) & (level > _FLOOR_DB)
    midi = np.full(n_frames, np.nan)
    conf = np.zeros(n_frames)
    search = cmnd[:, tau_min:tau_max]
    for i in np.nonzero(loud)[0]:
        row = search[i]
        under = np.nonzero(row < _THRESHOLD)[0]
        if under.size:
            j = int(under[0])
            while j + 1 < row.size and row[j + 1] < row[j]:
                j += 1
        else:
            j = int(np.argmin(row))
        tau = j + tau_min
        value = float(cmnd[i, tau])
        conf[i] = max(0.0, 1.0 - value)
        if conf[i] < min_confidence or tau <= 1 or tau >= tau_max:
            continue
        a, b, c = cmnd[i, tau - 1], cmnd[i, tau], cmnd[i, tau + 1]
        den = a - 2.0 * b + c
        shift = 0.0 if abs(den) < 1e-12 else float(np.clip(0.5 * (a - c) / den, -0.5, 0.5))
        midi[i] = 69.0 + 12.0 * np.log2(fs / (tau + shift) / 440.0)
    times = (np.arange(n_frames) * hop + window / 2.0) / fs
    return PitchTrack(times, midi, conf)


def median_midi(track: PitchTrack, start_s: float, end_s: float) -> tuple[float | None, float]:
    """Median pitch inside a time window and the share of its frames that are voiced."""
    inside = (track.times_s >= start_s) & (track.times_s < end_s)
    n = int(inside.sum())
    if n == 0:
        return None, 0.0
    values = track.midi[inside]
    values = values[np.isfinite(values)]
    if values.size == 0:
        return None, 0.0
    return float(np.median(values)), values.size / n


def track_notes(
    track: PitchTrack,
    *,
    min_length_s: float = 0.06,
    max_gap_s: float = 0.03,
    split_semitones: float = 0.6,
) -> list[HeardNote]:
    """Group voiced frames into notes.

    A note ends at an unvoiced gap longer than ``max_gap_s`` or when the pitch
    moves more than ``split_semitones`` away from the note's running median (so a
    slide between two notes becomes two notes, vibrato stays one).
    """
    notes: list[HeardNote] = []
    if track.times_s.size == 0:
        return notes
    hop = float(np.median(np.diff(track.times_s))) if track.times_s.size > 1 else _HOP_S
    current: list[int] = []

    def close() -> None:
        if not current:
            return
        start = float(track.times_s[current[0]] - hop / 2.0)
        end = float(track.times_s[current[-1]] + hop / 2.0)
        if end - start >= min_length_s:
            notes.append(
                HeardNote(
                    start_s=max(0.0, start),
                    end_s=end,
                    midi=float(np.median(track.midi[current])),
                    confidence=float(np.mean(track.confidence[current])),
                )
            )
        current.clear()

    for i in np.nonzero(track.voiced())[0]:
        i = int(i)
        if current:
            gap = float(track.times_s[i] - track.times_s[current[-1]])
            moved = abs(float(track.midi[i]) - float(np.median(track.midi[current])))
            if gap > max_gap_s + hop or moved > split_semitones:
                close()
        current.append(i)
    close()
    return notes
