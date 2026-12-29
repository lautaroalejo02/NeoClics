# harmony: what the audio plays

`src/muestra/harmony/` answers two questions with plain DSP (numpy and scipy, no
model, no new dependency): which notes does a bass line play, and which chord
rings in each bar. `pitch.py`, `chords.py` and `analysis.py` know nothing about
projects: they take arrays and return notes and chords, so they can be lifted
out as a standalone tool (their only import from the rest of Muestra is the
chroma in `ears/dsp.py`).

Users: the tool `source.harmony` (below) and ears' bar-by-bar tonal checks
(`docs/ears.md`, section 5).

## Pitch tracking (`pitch.py`)

YIN (de Cheveigné & Kawahara 2002) on the signal decimated to about 8 kHz: a
64 ms window every 10 ms, lags from 28 to 400 Hz, threshold 0.15, parabolic
refinement. A frame is voiced when its periodicity is at least 0.6 and its level
is within 45 dB of the loudest frame (and above -90 dBFS). `track_notes` groups
voiced frames into notes: a gap over 30 ms, or a move of more than 0.6 semitones
from the note's running median, starts a new one.

Measured (`tests/harmony/test_pitch.py`, synthetic harmonic tones, 48 kHz):

| case | result |
|---|---|
| E1 to Bb3 at 0, +30 and -40 cents | right note, error under 3 cents |
| fundamental 20 dB under its harmonics (bass through a highpass) | right pitch class |
| 24 and 44.1 kHz | error under 3 cents |
| silence, white noise | unvoiced (noise: under 5 % of frames) |
| the integration project's SFZ bass, 21 notes | 21/21, within 0.1 cents |

Cost: 0.09 s for 30 s of audio on the development Mac.

Not handled: two notes at once (it is monophonic), a note shorter than about
60 ms, and octave errors on a bass whose second harmonic dominates (the pitch
class stays right; the octave may not).

## Chords (`chords.py`, `analysis.py`)

Per bar, the pitch-class profile from `ears.dsp.chroma` (spectral peaks
55-2000 Hz, tuning-compensated) is correlated with chord templates: major and
minor triads, then dominant seventh, major seventh and minor seventh. A
template is what the chord's notes would light in that chroma, harmonics
included.

- **The lowest note names the chord.** A triad rooted on the bass wins over a
  fit up to 0.15 better elsewhere: A C E G is Am7 over an A and C6 over a C.
  The bass is the bass signal when one is given (`source.harmony`: the record's
  bass stem), else the audio's own content under 220 Hz.
- **Sevenths need their note.** A seventh is named only when the extra note
  carries at least 70 % of the mean weight of the third and fifth.
- **Two chords in a bar** only when the halves read as different triads, both
  with confidence >= 0.5, and the lowest note moved; with no low end to go by,
  only when the whole bar reads badly (confidence under 0.4).
- **Confidence** is the margin over the best chord with different notes;
  `N` = nothing scored 0.55.
- **Tuning.** The stretch's own tuning (when measurable) is removed before
  folding to semitones, so a record 35 cents sharp still reads C, not C#.

Measured (`tests/harmony/test_chords.py`, synthetic electric-piano chords): all
12 roots x 5 qualities with their bass; all triads without a bass; Dm G C C bar
by bar; Dm then G inside one bar; a C major 35 cents sharp.

Known limits, all seen on the ears corpus:

- A loud melody is part of what rings: D with a C# on top reads Dmaj7, and
  without a bass a B on top reads Bm7. The root survives when there is a bass.
- A bass much louder than the chords (a chop from the full mix) can flip the
  third: its fifth harmonic is the major third. Confidence falls to about 0.
- No sus, diminished, augmented, ninths or slash chords; no chord changes
  faster than half a bar.
- Nothing here was measured on real records or on separated stems yet. Expect
  lower confidence there; treat low confidence and `N` as "listen first".

## Tool `source.harmony`

Readonly. `muestra source harmony --project <p> --chop c1`.

| param | meaning |
|---|---|
| `chop` | a chop of `song.yaml`: reads exactly its audio and names everything as it sounds in the song (resample to `meta.bpm` + `pitch_semitones`, rounded to semitones; the remainder goes to `detune_cents`) |
| `source_id`, `start_downbeat`, `bars` (default 4, max 64) | without `chop`: a stretch of the record on its current grid, at the record's own pitch |
| `stem` | where chords are read; default the chop's stem, else `other` when separated, else `mix` |

Result: `progression` ("| Dm7 | G7 | Cmaj7 | C |"), `bars[{bar, start_s,
chords[{beat, chord, confidence}]}]`, `bass_notes[{beat, pitch, length_beats,
cents, confidence}]` with `beat` 1-based inside the stretch and lengths rounded
to sixteenths (ready to adapt into a track's `notes`), `key`, `bpm`,
`chords_from`, `bass_from`, `transposed_semitones`, `detune_cents`, and `text`
(the same in four lines).

`bass_from: "bass"` is the separated bass stem. Without separation the bass is
read from the mix under 160 Hz (`mix_lowpass`), with a stricter gate (25 dB
instead of 45) because the kick and the chords leak in; it is less reliable and
the text says so. Errors: `invalid_value` (neither `chop` nor `source_id`),
`ref_not_found` (unknown chop), `grid_mismatch` (no beat grid), `out_of_range`.
