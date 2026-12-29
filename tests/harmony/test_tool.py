"""source.harmony on a synthetic record with a known progression and bass line."""

import numpy as np
import pytest
import soundfile as sf

from muestra.harmony.tools import SourceHarmonyResult
from muestra.ingest.storage import import_source
from muestra.project import create_project, save_analysis
from muestra.registry import run_tool
from muestra.schemas.analysis import Analysis, Stems

from .test_chords import chord
from .test_pitch import tone

SR = 24000
BEAT = 0.5  # 120 BPM
BARS = [(2, "m7"), (7, "7"), (0, "maj7"), (0, "")]  # Dm7 G7 Cmaj7 C
FIRST = 0.25


def record(separated: bool, tmp_path):
    """Two rounds of the progression; returns (project, source_id)."""
    project = create_project(tmp_path / "project")
    n = int((FIRST + 8 * 4 * BEAT + 1.0) * SR)
    chords, bass = np.zeros(n), np.zeros(n)
    for bar in range(8):
        root, quality = BARS[bar % 4]
        at = int((FIRST + bar * 4 * BEAT) * SR)
        c = chord(root, quality, 4 * BEAT)
        c = c[:: 48000 // SR]  # the helpers synthesise at 48 kHz
        chords[at : at + c.size] += c
        for beat in (0, 2):  # the bass plays the root on 1 and 3
            b = tone(36 + root, 1.5 * BEAT)[:: 48000 // SR]
            start = at + int(beat * BEAT * SR)
            bass[start : start + b.size] += b
    path = tmp_path / "record.wav"
    sf.write(path, np.column_stack([chords + bass] * 2), SR)
    source_id, rel = import_source(project, path, None)
    stems = None
    if separated:
        folder = project.root / "cache" / "stems" / source_id
        folder.mkdir(parents=True)
        sf.write(folder / "other.wav", np.column_stack([chords] * 2), SR)
        sf.write(folder / "bass.wav", np.column_stack([bass] * 2), SR)
        stems = Stems(
            other=f"cache/stems/{source_id}/other.wav", bass=f"cache/stems/{source_id}/bass.wav"
        )
    beats = (FIRST + np.arange(34) * BEAT).tolist()
    save_analysis(
        project,
        Analysis(
            source_id=source_id,
            file=rel,
            duration_s=n / SR,
            sample_rate=SR,
            bpm_global=120,
            beats_s=beats,
            downbeats_s=beats[::4],
            stems=stems,
        ),
    )
    return project, source_id


def call(project, **params):
    result = run_tool("source.harmony", {"project": str(project.root), **params})
    assert result.ok, result.errors
    return SourceHarmonyResult.model_validate(result.data)


@pytest.mark.parametrize("separated", [True, False])
def test_progression_and_bass_line(tmp_path, separated):
    project, source_id = record(separated, tmp_path)
    data = call(project, source_id=source_id, start_downbeat=1, bars=4)
    assert data.progression == "| Dm7 | G7 | Cmaj7 | C |"
    assert data.bpm == pytest.approx(120, abs=0.1)
    assert data.chords_from == ("other" if separated else "mix")
    assert data.bass_from == ("bass" if separated else "mix_lowpass")
    assert data.transposed_semitones == 0
    # root on beats 1 and 3 of every bar
    heard = [(n.beat, n.pitch[:-1]) for n in data.bass_notes]
    assert heard == [
        (1, "D"),
        (3, "D"),
        (5, "G"),
        (7, "G"),
        (9, "C"),
        (11, "C"),
        (13, "C"),
        (15, "C"),
    ]
    assert all(n.length_beats == pytest.approx(1.5, abs=0.25) for n in data.bass_notes)
    assert all(abs(n.cents) < 5 for n in data.bass_notes)
    assert "Dm7 | G7" in data.text and "D2@1" in data.text


def test_starts_at_any_downbeat(tmp_path):
    project, source_id = record(True, tmp_path)
    data = call(project, source_id=source_id, start_downbeat=3, bars=2)
    assert data.progression == "| Cmaj7 | C |"
    assert data.start_s == pytest.approx(FIRST + 8 * BEAT, abs=0.01)
    assert [b.bar for b in data.bars] == [1, 2]


def test_chop_is_named_as_it_sounds_in_the_song(tmp_path):
    project, source_id = record(True, tmp_path)
    (project.root / "song.yaml").write_text(
        f"""schema_version: 0
meta: {{title: t, bpm: 120, key: C, length_bars: 4}}
sources:
- {{id: {source_id}, file: sources/record.wav}}
chops:
- id: c1
  source: {source_id}
  stem: other
  start_downbeat: 1
  length_beats: 16
  warp: {{mode: resample, pitch_semitones: 2}}
tracks:
- id: sample
  clips:
  - {{chop: c1, at_bar: 1}}
""",
        encoding="utf-8",
    )
    data = call(project, chop="c1")
    assert data.chop == "c1" and data.source_id == source_id
    assert data.transposed_semitones == 2
    assert data.progression == "| Em7 | A7 | Dmaj7 | D |"
    assert data.bass_notes[0].pitch == "E2"
    assert "+2 semitones" in data.text


def test_errors_say_what_to_do(tmp_path):
    project, source_id = record(False, tmp_path)
    for params, code in (
        ({}, "invalid_value"),
        ({"chop": "nope"}, "ref_not_found"),
        ({"source_id": source_id, "start_downbeat": 99}, "out_of_range"),
    ):
        result = run_tool("source.harmony", {"project": str(project.root), **params})
        assert not result.ok
        assert result.errors[0].code == code and result.errors[0].hint
