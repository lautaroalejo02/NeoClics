"""Tool ``source.harmony``: what a stretch of a record plays (chords, bass line)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import Field

from ..errors import MuestraError
from ..schemas._base import ContractModel, IdStr
from ..schemas.analysis import KeyEstimate
from ..schemas.song import StemName
from ..toolbase import ProjectScoped, ToolOutput
from .analysis import read_harmony
from .chords import PITCH_NAMES, transpose

__all__ = [
    "HarmonyBar",
    "HarmonyChord",
    "HarmonyNote",
    "SourceHarmonyParams",
    "SourceHarmonyResult",
    "TOOLS",
    "source_harmony",
]

_BASS_LOWPASS_HZ = 160.0
_MIX_BASS_SILENCE_DB = -25.0  # in a full mix other instruments leak under the cutoff


class SourceHarmonyParams(ProjectScoped):
    source_id: IdStr | None = Field(
        default=None, description="Source to read. Not needed with `chop`."
    )
    chop: IdStr | None = Field(
        default=None,
        description="A chop of song.yaml: reads exactly the audio it cuts and reports it "
        "AS IT SOUNDS IN THE SONG (the resample to meta.bpm and pitch_semitones included).",
    )
    start_downbeat: int | None = Field(
        default=None,
        ge=1,
        description="Without `chop`: downbeat (1-based, current grid) where the stretch starts.",
    )
    bars: int = Field(default=4, ge=1, le=64, description="Without `chop`: bars to read.")
    stem: StemName | None = Field(
        default=None,
        description="Stem the chords are read from. Default: the chop's stem, else `other` "
        "when the source is separated, else `mix`.",
    )


class HarmonyChord(ContractModel):
    beat: float = Field(description="1-based beat inside the bar where the chord starts.")
    chord: str = Field(description="Chord name (`Dm7`, `G7`, `A`); `N` = none recognised.")
    confidence: float = Field(ge=0.0, le=1.0)


class HarmonyBar(ContractModel):
    bar: int = Field(description="1-based bar inside the stretch.")
    start_s: float = Field(description="Where the bar starts in the source file, seconds.")
    chords: list[HarmonyChord]


class HarmonyNote(ContractModel):
    beat: float = Field(description="1-based beat inside the stretch (like a track's notes).")
    pitch: str = Field(description="Note name with octave, e.g. `A1`.")
    length_beats: float
    cents: float = Field(description="Deviation of the note from equal temperament at A440.")
    confidence: float = Field(ge=0.0, le=1.0)


class SourceHarmonyResult(ToolOutput):
    source_id: IdStr
    chop: IdStr | None = None
    start_s: float
    end_s: float
    bpm: float = Field(description="Tempo of the stretch in the source.")
    chords_from: StemName
    bass_from: Literal["bass", "mix_lowpass"] | None = Field(
        description="`bass` = the separated bass stem; `mix_lowpass` = the mix under "
        "160 Hz (less reliable: the kick is in there too); null = no bass line found."
    )
    transposed_semitones: int = Field(
        description="Semitones added to every name because of how the chop plays in the "
        "song (0 = names are the record's own pitch)."
    )
    detune_cents: float | None = Field(
        description="How far the result sits from equal temperament: the record's own "
        "tuning plus the part of the chop's resample that is not a whole semitone."
    )
    key: KeyEstimate | None
    bars: list[HarmonyBar]
    progression: str = Field(description="One chord cell per bar: `| Dm7 | G7 | C | C |`.")
    bass_notes: list[HarmonyNote]
    text: str = Field(description="Short summary to read.")


def _position_to_s(beats_s: list[float], pos: np.ndarray | float) -> np.ndarray:
    """Seconds at fractional beat index ``pos`` (extrapolates with the edge intervals)."""
    grid = np.asarray(beats_s, dtype=np.float64)
    idx = np.arange(grid.size, dtype=np.float64)
    pos = np.asarray(pos, dtype=np.float64)
    out = np.interp(pos, idx, grid)
    first, last = grid[1] - grid[0], grid[-1] - grid[-2]
    out = np.where(pos < 0, grid[0] + pos * first, out)
    return np.where(pos > idx[-1], grid[-1] + (pos - idx[-1]) * last, out)


def _s_to_position(beats_s: list[float], t: float) -> float:
    grid = np.asarray(beats_s, dtype=np.float64)
    idx = np.arange(grid.size, dtype=np.float64)
    if t <= grid[0]:
        return float((t - grid[0]) / (grid[1] - grid[0]))
    if t >= grid[-1]:
        return float(idx[-1] + (t - grid[-1]) / (grid[-1] - grid[-2]))
    return float(np.interp(t, grid, idx))


def source_harmony(p: SourceHarmonyParams) -> SourceHarmonyResult:
    """Read what a stretch of a record plays: the chord of every bar (two when it
    changes mid-bar) and the notes of the bass line, on the source's beat grid.
    Use it before writing a bass or chords over a sample, and to see why a bass
    clashes. With `chop` the names are the ones that sound in the song. Chords
    are major/minor triads and sevenths read from the notes that ring; `N` and a
    low confidence mean "listen before trusting it"."""
    from ..ingest.audio import decode
    from ..ingest.chops import stem_path
    from ..project import load_analysis, load_song, open_project
    from ..project.validate import _beat_index_at

    project = open_project(Path(p.project))
    chop = None
    song_bpm = None
    if p.chop is not None:
        song = load_song(project)
        chop = next((c for c in song.chops if c.id == p.chop), None)
        if chop is None:
            raise MuestraError.one(
                "ref_not_found",
                f"song.yaml has no chop {p.chop!r}.",
                path="chop",
                value=p.chop,
                hint="Use a chop id from song.yaml, or pass source_id + start_downbeat.",
            )
        song_bpm = float(song.meta.bpm)
    source_id = chop.source if chop is not None else p.source_id
    if source_id is None:
        raise MuestraError.one(
            "invalid_value",
            "Pass `chop`, or `source_id` with `start_downbeat`.",
            path="source_id",
            hint="For example chop='c1', or source_id='src1', start_downbeat=5, bars=4.",
        )
    analysis = load_analysis(project, source_id)
    if len(analysis.beats_s) < 2 or not analysis.downbeats_s:
        raise MuestraError.one(
            "grid_mismatch",
            f"Source {source_id!r} has no beat grid to read bars from.",
            path="source_id",
            value=source_id,
            hint="Run source.analyze, and check the grid with source.preview_grid.",
        )
    beats_per_bar = analysis.grid.beats_per_bar if analysis.grid else 4
    downbeat = chop.start_downbeat if chop is not None else (p.start_downbeat or 1)
    if downbeat > len(analysis.downbeats_s):
        raise MuestraError.one(
            "out_of_range",
            f"Source {source_id!r} has {len(analysis.downbeats_s)} downbeats.",
            path="start_downbeat",
            value=downbeat,
            hint=f"Use a downbeat between 1 and {len(analysis.downbeats_s)}.",
        )
    beat_index, _ = _beat_index_at(analysis.beats_s, analysis.downbeats_s[downbeat - 1])
    start_pos = beat_index + (chop.start_offset_beats if chop is not None else 0.0)
    length_beats = chop.length_beats if chop is not None else float(p.bars * beats_per_bar)
    n_bars = max(1, math.ceil(length_beats / beats_per_bar - 1e-9))
    edges = [min(i * beats_per_bar, length_beats) for i in range(n_bars + 1)]
    edge_s = _position_to_s(analysis.beats_s, start_pos + np.asarray(edges))
    start_s, end_s = float(edge_s[0]), float(min(edge_s[-1], analysis.duration_s))
    if end_s - start_s < 0.2:
        raise MuestraError.one(
            "out_of_range",
            "That stretch lies outside the audio.",
            path="start_downbeat",
            value=downbeat,
            hint="Pick an earlier downbeat or fewer bars.",
        )

    separated = analysis.stems is not None
    chords_from = p.stem or (chop.stem if chop is not None else None)
    if chords_from is None or chords_from in ("drums", "bass"):
        chords_from = "other" if separated and analysis.stems.other else "mix"
    tonal, sr = decode(stem_path(project, analysis, chords_from))
    bass_from = None
    if separated and analysis.stems.bass:
        bass_audio, bass_sr = decode(stem_path(project, analysis, "bass"))
        bass_from = "bass"
    else:
        from ..ears import dsp

        mix, bass_sr = (
            (tonal, sr) if chords_from == "mix" else decode(stem_path(project, analysis, "mix"))
        )
        bass_audio = dsp.lowpass(dsp.mono(mix), bass_sr, _BASS_LOWPASS_HZ, order=8)
        bass_from = "mix_lowpass"

    def cut(audio: np.ndarray, rate: int) -> np.ndarray:
        mono = audio.mean(axis=1) if audio.ndim > 1 else audio
        return np.asarray(mono[int(start_s * rate) : int(end_s * rate)], dtype=np.float64)

    bass_cut = cut(bass_audio, bass_sr)
    if bass_sr != sr:  # stems share the source rate; a lossy mix may not
        from scipy.signal import resample_poly

        g = math.gcd(sr, bass_sr)
        bass_cut = resample_poly(bass_cut, sr // g, bass_sr // g)
    bars_s = [
        (float(edge_s[i] - start_s), float(min(edge_s[i + 1], end_s) - start_s))
        for i in range(n_bars)
    ]
    harmony = read_harmony(
        cut(tonal, sr),
        sr,
        bars_s,
        bass=bass_cut,
        beats_per_bar=beats_per_bar,
        bass_silence_db=-45.0 if bass_from == "bass" else _MIX_BASS_SILENCE_DB,
    )

    local_bpm = 60.0 * length_beats / max(end_s - start_s, 1e-9)
    shift = 0.0
    if chop is not None and song_bpm:
        shift = chop.warp.pitch_semitones
        if chop.warp.mode == "resample":
            shift += 12.0 * math.log2(song_bpm / local_bpm)
    semitones = int(round(shift))
    residual = (shift - semitones) * 100.0
    detune = None if harmony.tuning_cents is None else harmony.tuning_cents + residual
    if detune is None and abs(residual) >= 1.0:
        detune = residual

    bars = [
        HarmonyBar(
            bar=b.bar,
            start_s=round(start_s + b.start_s, 3),
            chords=[
                HarmonyChord(beat=beat, chord=transpose(c, semitones).name, confidence=c.confidence)
                for beat, c in b.chords
            ],
        )
        for b in harmony.bars
    ]
    progression = "| " + " | ".join(" ".join(c.chord for c in b.chords) for b in bars) + " |"
    offset = harmony.tuning_cents or 0.0
    notes = []
    for n in harmony.bass_notes:
        midi = n.midi - offset / 100.0
        pitch = int(round(midi)) + semitones
        if not 0 <= pitch <= 127:
            continue
        a = _s_to_position(analysis.beats_s, start_s + n.start_s) - start_pos
        b = _s_to_position(analysis.beats_s, start_s + n.end_s) - start_pos
        notes.append(
            HarmonyNote(
                beat=round(a * 4) / 4 + 1.0,
                pitch=f"{PITCH_NAMES[pitch % 12]}{pitch // 12 - 1}",
                length_beats=max(0.25, round((b - a) * 4) / 4),
                cents=round((midi - round(midi)) * 100.0 + offset + residual, 1),
                confidence=round(float(np.clip(n.confidence, 0.0, 1.0)), 2),
            )
        )
    if not notes:
        bass_from = None
    key = None
    if harmony.key is not None:
        pc, mode, conf = harmony.key
        key = KeyEstimate(tonic=PITCH_NAMES[(pc + semitones) % 12], mode=mode, confidence=conf)

    where = f"chop {chop.id}" if chop is not None else f"{source_id} from downbeat {downbeat}"
    lines = [f"{where}, {n_bars} bar{'s' if n_bars != 1 else ''} at {local_bpm:.1f} BPM"]
    if semitones or chop is not None:
        lines[0] += (
            f", named as it sounds in the song ({semitones:+d} semitones)"
            if semitones
            else ", named as it sounds in the song"
        )
    lines.append(f"Chords ({chords_from}): {progression}")
    if key is not None:
        lines.append(
            f"Key: {key.tonic}{'m' if key.mode == 'minor' else ''} "
            f"(confidence {key.confidence:.2f})"
        )
    if notes:
        shown = ", ".join(f"{n.pitch}@{n.beat:g}" for n in notes[:24])
        more = f" (+{len(notes) - 24} more)" if len(notes) > 24 else ""
        source = "bass stem" if bass_from == "bass" else "mix under 160 Hz, less reliable"
        lines.append(f"Bass ({source}), note@beat: {shown}{more}")
    else:
        lines.append("Bass: no clear bass line found.")
    if detune is not None and abs(detune) >= 15.0:
        lines.append(
            f"Tuning: {detune:+.0f} cents from equal temperament; an instrument at A440 "
            "will beat against it."
        )
    return SourceHarmonyResult(
        source_id=source_id,
        chop=chop.id if chop is not None else None,
        start_s=round(start_s, 3),
        end_s=round(end_s, 3),
        bpm=round(local_bpm, 2),
        chords_from=chords_from,
        bass_from=bass_from,
        transposed_semitones=semitones,
        detune_cents=None if detune is None else round(detune, 1),
        key=key,
        bars=bars,
        progression=progression,
        bass_notes=notes,
        text="\n".join(lines),
    )


TOOLS = [
    (
        "source.harmony",
        source_harmony,
        SourceHarmonyParams,
        SourceHarmonyResult,
        {"readonly": True, "cli": ("source", "harmony")},
    ),
]
