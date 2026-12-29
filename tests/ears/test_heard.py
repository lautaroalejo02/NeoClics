"""Bar-by-bar hearing: the sample's chords, the bass as it sounds, wrong bass notes."""

import shutil

import yaml

from muestra.ears.core import analyze
from muestra.ears.corpus import PROGRESSION
from muestra.harmony.chords import PITCH_NAMES
from muestra.project import open_project

from .conftest import codes


def _rewrite_bass(project, tmp_path, change):
    """A copy of the project whose render snapshot has different WRITTEN bass notes
    (the audio stays): change(bar, pitch) -> new pitch."""
    root = tmp_path / "copy"
    shutil.copytree(project.root, root)
    path = root / "renders" / "v001" / "song.yaml"
    song = yaml.safe_load(path.read_text(encoding="utf-8"))
    bass = next(t for t in song["tracks"] if t["id"] == "bass")
    for note in bass["notes"]:
        note["pitch"] = change(int((note["beat"] - 1) // 4) + 1, note["pitch"])
    path.write_text(yaml.safe_dump(song, sort_keys=False), encoding="utf-8")
    return open_project(root)


def test_clean_render_reads_the_progression_and_stays_quiet(render):
    _project, m = render()
    chords = m.tonal.chords
    assert [c.track for c in chords] == ["sample"]
    roots = [b.chords[0].chord for b in chords[0].bars]
    expected = [PITCH_NAMES[root] for root, _ in PROGRESSION]
    for i, name in enumerate(roots):
        assert name.startswith(expected[i % 4]), (i, name)
    assert chords[0].repeats_every_bars == 4
    heard = m.tonal.bass_heard[0]
    assert (heard.track, heard.source, heard.semitone_offset) == ("bass", "written", 0)
    assert heard.notes_checked >= 16 and abs(heard.cents) < 5
    assert m.tonal.bass_vs_chords == []
    assert not {a.code for a in m.alarms} & {"bass_chord_clash", "bass_pitch_off", "bass_detuned"}


def test_clash_says_what_each_one_plays(render):
    _project, m = render(transpose_semitones=1)
    alarm = next(a for a in m.alarms if a.code == "bass_sample_clash")
    assert "The sample plays | Gm | Eb | F |" in alarm.message
    assert "the bass plays F#, D, E, C#" in alarm.message
    # the whole-song clash is one finding, not two
    assert "bass_chord_clash" not in codes(m)
    assert m.tonal.bass_vs_chords and m.tonal.bass_vs_chords[0].share > 0.5


def test_instrument_that_sounds_a_semitone_from_its_notes(render, tmp_path):
    project, _m = render()
    m = analyze(_rewrite_bass(project, tmp_path, lambda bar, pitch: pitch - 1), "v001")
    alarm = next(a for a in m.alarms if a.code == "bass_pitch_off")
    assert alarm.value == 1 and alarm.track == "bass"
    assert "1 semitone above its written notes" in alarm.message
    assert "by -1 semitones" in alarm.fix
    assert m.tonal.bass_heard[0].semitone_offset == 1


def test_wrong_bass_notes_in_two_bars_only(render, tmp_path):
    project, m0 = render()
    assert "bass_sample_clash" not in codes(m0)
    # bars 3 and 7 are E: write F there (a minor second over the root)
    wrong = _rewrite_bass(
        project, tmp_path, lambda bar, pitch: pitch + 1 if bar in (3, 7) else pitch
    )
    m = analyze(wrong, "v001")
    clash = m.tonal.bass_vs_chords[0]
    assert clash.bars == [3, 7]
    assert clash.examples[0] == "F over E (bar 3)"
    alarm = next(a for a in m.alarms if a.code == "bass_chord_clash")
    assert alarm.severity == "warn" and alarm.bar == 3 and alarm.count >= 2
    assert "F over E (bar 3)" in alarm.message
    # a quarter of the notes differ from the sound: not a transposed instrument
    assert "bass_pitch_off" not in codes(m)


def _ctx(chops, tracks):
    from types import SimpleNamespace as NS

    song = NS(
        chops=[NS(id=cid, stem=stem, source=source) for cid, stem, source in chops],
        tracks=[NS(id=tid, clips=[NS(chop=c) for c in cut]) for tid, cut in tracks.items()],
    )
    return NS(song=song, track=lambda tid: next((t for t in song.tracks if t.id == tid), None))


def test_chords_are_not_read_from_drum_or_vocal_stems():
    from muestra.ears.heard import _carries_chords

    ctx = _ctx(
        [("d", "drums", "rec"), ("v", "vocals", "rec"), ("o", "other", "rec"), ("m", "mix", "rec")],
        {
            "recdrums": ["d"],
            "voice": ["v", "v"],
            "band": ["o"],
            "both": ["v", "m"],
            "oneshots": [None],
        },
    )
    carries = {t.id: _carries_chords(ctx, t) for t in ctx.song.tracks}
    assert carries == {
        "recdrums": False,
        "voice": False,
        "band": True,
        "both": True,
        "oneshots": True,
    }


def test_a_records_own_bass_is_not_checked_against_its_own_chords():
    from muestra.ears.heard import _same_record

    ctx = _ctx(
        [("b", "bass", "rec"), ("o", "other", "rec"), ("x", "other", "other-rec")],
        {"bass": ["b"], "band": ["o"], "loop": ["x"], "synth-bass": []},
    )
    assert _same_record(ctx, "bass", "band")
    assert not _same_record(ctx, "bass", "loop")
    assert not _same_record(ctx, "synth-bass", "band")  # a written bass is always checked
