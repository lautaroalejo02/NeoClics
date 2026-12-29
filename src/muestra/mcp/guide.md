# Muestra: short guide for agents

Shared conventions: use the current project unless `project` is supplied.
Song bars/beats and source downbeat indices are 1-based; `range_bars` is
`[start,end)` (end exclusive); clip preview indices are 0-based. Suffixes:
`_s` seconds, `_ms` milliseconds, `_hz` Hertz, `_db` decibels. Returned paths
are project-relative. Fix errors using their hints. Long tools report progress;
wait for completion. Windows paths accept both separators; prefer forward slashes.

Muestra is a local studio: you edit `song.yaml` and call these tools; the human
(Lautaro, speaks rioplatense Spanish, does not use DAWs) listens in the browser and comments.
Muestra calls no LLM. **You cannot hear**: your ears are the ears metrics (alarms) and their
feedback. The full skill (future funk recipe, `song.yaml` reference, alarms, translating
comments) is in `skills/muestra/SKILL.md` of the Muestra repo.

1. **Start, always:** `project_open` (absolute path) → `feedback_read(cursor=<last
   next_cursor>)` → `versions_list` → `versions_get(<latest>)` and read `metrics_summary` →
   `song_state` (the song + the "unsaved changes" the human made in the browser editor:
   they are theirs, do not overwrite them). Only then change something. The UI: `muestra
   serve --project <p> --open`. For small changes you can use `song_edit` (ops by path:
   `{op: hit, track, lane, bar, step, velocity: null}`, `{op: set, path, value}`, ...).
   What the human plays on the keyboard (pads) is kept in takes: `pads_get`, `pads_take_get`;
   "use what I recorded" = `pads_commit(take_id, at_bar, repeat|until_bar)`.
2. **Source:** `source_import(path)` → first `source_analyze` on the mix (~20–30 s,
   no separation): bpm, key and reliable/doubtful `reliability.regions`; it does not fail
   on irregular bars. With no pulse, BPM and grid are null and the beats are empty.
   Then `source_separate` if you need stems (4–6.5 min per 3–4 min track on this
   laptop; tell the human). It attaches stems without moving the grid or re-analysing.
   **Grid:** if `grid.ask_human`, `source_preview_grid(alternatives=true)` and have the human
   listen for whether the high click lands on the downbeat; `window_s=[start,end]` targets a
   region. Fix it with `source_regrid` (`tempo_factor`
   0.5/1/2, `downbeat_shift_beats`; absolute and reversible). Never double `meta.bpm`
   to compensate for a misread grid.
3. **Chops:** set `meta.bpm` first (previews use that tempo). `source_find_chops`
   (`stem: other`, `length_beats` 8 or 16) → pick with `chops_choose(mode=auto)` and explain
   why in musical terms. A manual choice by the human (`chop_choice`) wins.
   "The riff at 0:15": `source_find_chops(at_s="0:15", length_beats=8)` in one call.
   It uses reliable regions by default (`allow_unreliable=true` to explore others).
   Windows use the grid of the full file: do not trim/re-import to verify.
   **Before writing a bass or chords over a chop:** `source_harmony(chop="c1")` gives the
   chord of every bar and the record's bass notes, named as they sound in the song. Low
   confidence or `N` means: ask the human to listen.
4. **Arrangement:** edit `song.yaml` keeping its comments. Bars/beats are 1-indexed,
   `start_downbeat` 1-based, `range_bars` [start, end), `clip:<track>:<i>` 0-based;
   units by suffix (`_ms`, `_hz`, `_db`, `_beats`). Bass and keys as repeating phrases
   (`phrases: [{id, length_bars, notes}]` + on the track `phrases: [{phrase: id}]`).
   Instruments: `finger-bass`,
   `slap-bass`, `synth-bass`, `rhodes`, `brass-stab`, `pad`. Drums: `library_kits`
   (`disco-01`...) and `library_search` by measured descriptors.
5. **Key:** with `warp.mode: resample`, semitones = 12·log2(meta.bpm/local_bpm). Choose
   `meta.bpm` to land on a whole semitone and put the bass in that key.
6. `song_validate` and fix every issue (`path`, `code`, `hint`). Try it with
   `render(draft=true, range_bars=[1,5], analyze=true)`: no version/commit/tag, it plays
   in the UI. Ears afterwards: `ears_analyze(version=<draft_id>)`. When it is ready,
   `render(request=<what the
   human said>, summary=<what changed, in plain producer English>, agent=<you>)`.
7. **Ears before showing:** fix clipping, clicks, kick/bass clashes, sidechain that does not
   duck, chop off the grid, bass out of key; re-render. Doubtful findings (spectral
   balance, tuning with low confidence/info) are asked about; do not fix them automatically.
   Also read the skipped checks and their reasons. No alarms does not mean it sounds
   good.
8. **Present:** what you changed, what you measured, what to listen for and at which second.
   Never say it sounds good.
9. **Iterate:** `feedback_read` (its `digest`: requests about an editor selection
   say exactly what was pointed at and the `song_edit` op that touches it), 1-3 changes on
   the same theme per version, `ears_compare` and
   `versions_diff` to explain; `versions_restore` if they prefer an earlier one.
   `versions_prune` proposes a cleanup (dry-run); `dry_run=false` runs it without losing
   history. Phone: `muestra serve --host 0.0.0.0 --project <p>` and the full link with
   `?token=...`.

Everything returns `{tool, ok, data, files, errors, hint}`; on `ok: false` follow the hints.
The CLI diagnostic `muestra doctor` is the exception: `{ok,checks}` when redirected.
`not_implemented` is not a success. Unexpected errors: `cache/logs/muestra.log`. Never
buy, subscribe to or sign up for anything.
