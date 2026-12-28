# muestra-ui (WP8)

The local listening room for Muestra: listen to each version the agent
renders, compare any two **instantly at the same position**, mute/solo the
render's stems without re-rendering, pick sample chops, and leave feedback
(likes, timestamped comments, A/B choices) that the agent reads from
`feedback.jsonl` before its next iteration. UI language: English (all copy
lives in the components and in `src/text/en.ts`).

React 19 + Vite 8 + TypeScript 6, Web Audio for playback. No CDN, no
telemetry, no external requests: fonts are bundled, the app works offline.

## Quick start

```sh
cd ui
npm ci
npm run dev:all        # mock API on :8777 + Vite on http://localhost:5173
```

Or in two terminals: `npm run mock` and `npm run dev`. Vite proxies `/tools`,
`/files`, `/jobs`, `/events`, `/project` and `/waveform` to `MUESTRA_API`
(default `http://localhost:8777`), so dev is same-origin like production.

Against the real API instead of the mock:

```sh
muestra serve --project path/to/project        # prints its URL, default :8765
MUESTRA_API=http://localhost:8765 npm run dev
```

## Scripts

| | |
|---|---|
| `npm run dev` | Vite dev server (proxy to `MUESTRA_API`) |
| `npm run mock` | mock API (see below) |
| `npm run dev:all` | both |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run lint` | ESLint (typescript-eslint, react-hooks) |
| `npm test` | unit + engine + component tests (Vitest, jsdom). Component tests spawn the mock server on a free port. |
| `npm run build` | typecheck + production build to `ui/dist` |
| `npm run test:e2e` | build, then Playwright on Chromium (desktop + phone), Firefox and WebKit against the mock serving `ui/dist`. Playwright's WebKit for Windows has **no Web Audio**: audio tests skip there (the app is checked to degrade gracefully) |
| `npm run test:e2e:real` | build, then Playwright against the REAL muestra-api serving `ui/dist` for a real project built by `tests/integration/e2e_server.py` (needs `uv` on PATH or `MUESTRA_UV`): play, A/B, mute, a comment reaching `feedback.jsonl`, a CLI render showing up live |
| `npm run e2e:install` | download Playwright's Chromium, Firefox and WebKit once |
| `node scripts/stem-bench.mjs <project>...` | offline bench of stem-bus candidates (compressor vs worklet limiter) on real renders |
| `node scripts/stem-real-bench.mjs <url>` | stem-mode peak/level of every version of a project served by `muestra serve`, through the app's own engine |
| `node scripts/shots.mjs <url> <dir>` | screenshots at 1440 / 390 / landscape, dark and light |

## How it is served in production

`npm run build` writes static files to `ui/dist` (relative asset paths,
`base: "./"`). The API (`muestra serve`, WP7) serves `ui/dist/index.html`
at `/` and the assets beside it, **on the same origin** as the contract
routes, so the app talks to `""` (same origin) with no configuration. There
are no client-side routes. To point a build at another origin, open it with
`?api=http://host:port` (the API then needs CORS) or build with
`VITE_MUESTRA_API=...`.

The mock does the same: with a build present, `npm run mock` and open
<http://localhost:8777>.

## Keyboard

| Key | |
|---|---|
| `Space` | play / pause |
| `S` | switch A ⇄ B at the same position (gapless) |
| `A` / `B` | hear A / hear B |
| `X` / `Y` | blind mode: hear X / Y |
| `L` | loop on/off (drag on the waveform to choose bars; drag the edges or the region to adjust) |
| `←` / `→` | one beat back / forward (`⇧` = one bar) |
| `M` | comment at the playhead: type, `Enter` sends, `Esc` cancels; playback keeps going |
| `1`…`9` | jump to version 1…9 (keeps the position) |
| `↑` / `↓` | volume |
| `?` | shortcuts help |

Shortcuts are ignored while typing; sliders keep their own arrow keys.

## The mock (`ui/mock/`)

A Node server implementing the contract surface from `docs/contracts.md`
against a **copy** of `fixtures/example-project` (written to
`ui/mock/.project`, git-ignored; the fixture itself is never modified):

- `POST /tools/<mcp_name>` with the `ToolResult` envelope: `project_open`,
  `song_get`, `versions_list|get|diff`, `feedback_read|append`,
  `chops_list|choose`, and `render`/`source_separate` as jobs.
  `feedback.append` and `chops.choose` **validate against `schemas/`** (ajv)
  and reject what the real API would reject.
- `GET /files/...` with HTTP Range, audio only, restricted to `renders/` and `cache/previews/` (like muestra-api).
- `GET /jobs/<id>`, `WS /events` (`job.updated`, `version.created`,
  `feedback.appended`, `candidates.created`).
- `GET /project` and `GET /waveform?path=&points=` in muestra-api's real shapes
  (`MOCK_ACCEL=0` turns them off to exercise the tools-only fallback).

At startup it derives a meaningful history from the single fixture render:
v001 is extended to 8 bars (the fixture render is 1 bar) with a synthesized
bass line (the fixture's bass stem is silent), and v002–v004 are made with
real DSP on the stems (filter sweep, gain, saturation, high-pass), each mix
rebuilt as master(sum of stems). v004 branches from v002, so the history is
a tree. Loudness/spectral/masking metrics are **measured** from that audio
(RMS-based approximations), so loudness matching has real work to do. It
also writes ten feedback lines on that timeline (one still "pendiente").

With `MOCK_DEMO=1` (default) it starts a 60 s stem separation job after 3 s
and "the agent" renders a new version after 25 s, to show live updates.

| env | default | |
|---|---|---|
| `PORT` | 8777 | `0` = any free port (printed) |
| `MOCK_DEMO` | 1 | demo jobs |
| `MOCK_ACCEL` | 1 | `/project` and `/waveform` |
| `MOCK_BARS` | 8 | render length |
| `MOCK_PROJECT_DIR` | `ui/mock/.project` | where the copy lives |
| `MOCK_RENDER_MS` | 6000 | simulated render time |

Test-only routes: `GET /debug/received` (every feedback event received, with
its schema verdict), `POST /debug/render?ms=`, `POST /debug/separate`,
`POST /debug/reset`.

## Layout of the code

```
src/api/        types.ts (contract types), client.ts (the ONLY place that knows routes)
src/audio/      engine.ts (Web Audio), mixer.ts (mute/solo rules), wav.ts (decoder), signal.ts
src/music/      time.ts (bars/beats math, loops, A/B mapping)
src/feedback/   events.ts (schema-valid feedback builders)
src/state/      store.ts (state + actions), derive.ts (pure derivations), react.tsx (hooks)
src/ui/         components (Player, Waveform, Versions, Mixer, Feedback, Chops, Ears, Chrome, keys)
mock/           mock API + WAV/DSP helpers + schema validators
test/           Vitest; e2e/ Playwright
```

## Audio engine

React never drives audio: the store calls engine methods; the playhead and
time readout are painted from `requestAnimationFrame` straight to the DOM.

- **One deck per version.** All of its sources — `mix.wav`, every track stem
  and (on demand) the drum-lane stems — are started with the *same*
  `start(when, offset)`, so they are sample-synchronous for the whole run.
- **Mix vs stems.** Per contract the stems are pre-master and the mix is
  post-master. With the mixer untouched you hear `mix.wav`. Mute, solo, a
  fader move or a lane control crossfades (15 ms) to the summed stems and the
  player shows "listening to stems without master". The stem sum has far more crest
  than the mastered mix, so it goes through a **stem bus** (below) and is
  level-matched to the mix *after* limiting (RMS, clamped ±18 dB). Nothing is restarted or re-rendered: it is a
  gain change on the running graph. Lane mute/solo swaps that track's stem
  for its level-matched lane stems.
- **Stem bus (WP14).** Level-matched stems peaked at +2 to +5 dBFS on the
  real renders (13 of 17 clipped at the speaker with the default 0.85
  volume): the browser hard-clipped kicks as soon as you touched mute/solo.
  Now stems pass a look-ahead brickwall limiter (`audio/limiter.ts`, 5 ms
  look-ahead, 60 ms release, ceiling −1 dBFS like the masters, stereo-linked;
  the ceiling is provable: `test/limiter.test.ts`) running as an
  AudioWorklet. The mix path is delayed by the same 5 ms so the mix ⇄ stems
  crossfade stays aligned. Chosen by measurement (`scripts/stem-bench.mjs`,
  20 real renders, OfflineAudioContext): the limiter held exactly −1.0 dBFS
  and was the closest to the mastered mix on average; DynamicsCompressor
  variants overshot or changed the level by 1 to 2 dB. Where AudioWorklet
  does not exist (it needs a **secure context**: a phone on plain
  `http://192.168…` has none) the bus is DynamicsCompressor + a WaveShaper
  that hard-bounds at 0.99, level-matched by an offline render of that exact
  chain. `engine.renderOffline()` renders the real graph offline for tests
  (`e2e/stems.spec.ts`).
- **A/B.** The incoming version is started at context time `T = now + 12 ms`
  at the position the outgoing version will have at `T`, mapped by bar/beat
  (identity for equal timing; tempo or range differences map musically), and
  a 20 ms equal-power crossfade runs at `T`. Both positions come from the
  same clock arithmetic, so the switch is gapless and sample-accurate
  (verified by the engine tests and the e2e test: `toOffset === fromPos`).
- **Loudness match** (default on): during A/B the louder version is turned
  down to the quieter one's integrated LUFS (from `metrics.json`); never up,
  so it cannot clip. The UI says by how much.
- **Seeks and loop edits** restart the run behind a 6 ms fade (no clicks).
  Loops are kept in absolute song beats, so they mean the same bars in every version.
- **Decoding.** The AudioContext is created at the render's sample rate so
  nothing is resampled. `decodeAudioData` first; if a browser rejects a WAV
  (e.g. 32-bit float), `src/audio/wav.ts` decodes it (PCM 8/16/24/32, float
  32/64, `WAVE_FORMAT_EXTENSIBLE`).
- **Memory.** Decoded audio is held in an LRU over a byte budget (640 MB,
  220 MB on phones / low-memory devices); the A/B pair is pinned, lane stems
  load only when used. Waveform peaks are kept separately (tiny).
- **Autoplay policy.** The first click/tap/key anywhere unlocks the context;
  until then the transport says "Tap play to enable audio".

See `API-NEEDS.md` for exactly what the UI expects from the API.

## Arrangement: the arrangement editor (WP16)

The default view when the server has `song.edit` (older servers and the mock
fall back to the listening room, "Listen to versions"). It shows and plays the
WORKING song (`song.yaml`), not a render:

- **Timeline** (`src/ui/editor/Timeline.tsx`, drawn on one canvas by
  `src/editor/draw.ts`; only the visible part is drawn): ruler with loop (drag
  on it), clip passes with their waveform and repeat seams, drum step grids
  (pattern hits pink, single-bar exceptions amber, free hits as blue
  diamonds; height = velocity), piano roll strips (expand ▸; scale of
  `meta.key` shaded, tonic highlighted), automation lanes ("auto"). Track
  headers: mute (saved), solo (listening only), status dot (green = exact with
  fx, blue = preview, amber = preparing).
- **Editing** (`src/editor/actions.ts` → `ops.ts`): every gesture becomes
  `song.edit` ops, applied locally at once (1-3 ms measured), then persisted
  (bursts are batched into one call). Undo/redo replay the inverse ops; the
  backend journal makes them byte-identical in `song.yaml`. If the agent
  changed the same element meanwhile the edit is refused, the editor reloads
  and says so; edits to other elements are re-applied on top.
- **Inspector** (`Inspector.tsx`): the real parameters of the selection, with
  units, the track's fx chain, the lane's sound with a library browser
  (`library.search` + audition), and "Ask the agent" (a `comment` event with
  a structured `selection`).
- **Source view** (`SourceView.tsx`): the source with its analysed grid,
  reliable regions and chops; drag a region → "Create chop" (also placed on a
  clip track), drag a chop's edges to change it, click to audition.
- **Audio** (`src/audio/arrangement.ts`, owned by the same `AudioEngine`, which
  now has a second transport source `"editor"`): a look-ahead scheduler (25 ms
  tick, 200 ms horizon) on the Web Audio clock plays the pieces from
  `song.pieces`. An edit swaps the event list without restarting: removed
  events already scheduled fade out in 4 ms, new ones inside the window are
  scheduled at once, long clip passes start mid-way. Each track plays its WET
  stem (rendered with its fx/automation, equal to the version's stem to -145 dB)
  when it matches the song, else its dry events with filters, gain fx and an
  approximate sidechain. Not reproduced: the master chain (compressor,
  limiter, `target_lufs`); the mix goes through the stem-bus limiter and is
  level-matched to the last render. `F` renders a draft of the current state
  and plays it at the same position ("render final").
- **One-shot path** for instant audition and the WP17 pads:
  `engine.playOneShot(buffer, {when?, gain?, pan?, offset?, duration?})`.
- **Measure** (`scripts/editor-measure.mjs <url> perf|fidelity|latency`) and
  look (`scripts/editor-shots.mjs <url> <dir>`) on a real server.

## Pads (WP17)

`Pads` in the Arrangement toolbar (or `K`) opens a panel under the timeline: a 3×8 pad grid
on the computer keyboard, by PHYSICAL key (`KeyboardEvent.code`: Z…`,` / A…K / Q…I, the
same shape on QWERTY, AZERTY, QWERTZ; key caps show the user's layout when Chromium tells
us), with mouse and multi-touch (pointer events). While the pads are ON they capture those
keys (window capture phase); `Esc` turns them off and gives the keyboard back to the
editor. `1`–`4` banks, `Space` play, `Enter` record/stop, `⌫` undo the last pass, `0`
metronome, `⇧` = accent (computer keys have no velocity: each pad has a normal and an
accent level).

- **Code**: `src/pads/keymap.ts` (layout, key classification), `model.ts` (types, quantise
  mirror of `muestra.pads.process` with shared vectors, latency math, choke rule, overdub
  merge), `player.ts` (voices, choke/gate fades, metronome), `store.ts` (banks, takes,
  recording, persistence), `src/ui/pads/PadsView.tsx` + `pads.css`.
- **Audio path**: keydown → `classifyKey` → `PadsStore.press` → `PadsPlayer.press` →
  `src.start(now)`: synchronous, no awaits, no React (pads light by toggling a class on the
  DOM node); auto-repeat ignored. Buffers are prepared when the bank loads: files as
  one-shots, slices/tuned/reversed sounds as `song.pieces` voices (rendered by the
  renderer's `lane_sound`), note pads as rendered single notes. The pads bypass the stem
  bus (its 5 ms look-ahead) through a zero-latency soft clipper to the master.
- **Recording** against the editor transport: over a loop (each pass adds, like a looper;
  a pass is saved when it ends) or from stopped with a 1-2 bar count-in. A press is placed
  at the ctx time that was audible at the event's `timeStamp` (`getOutputTimestamp`), minus
  the base's stem-bus delay and the calibrated offset of this output (tap-along helper,
  `localStorage` per output device). Takes are saved to `pads/takes/` while recording
  (every pass, every 3 s) and mirrored to `localStorage` on every press (≤ 250 ms, trailing
  write): a reload mid-take recovers it on the next load.
- **Takes**: rename, quantise (non-destructive), audition over the base (a virtual track
  built exactly like the committed one), "Add to song" (new pads track or layered
  into a drum track, at a bar, N times or looped until a bar; `pads.commit` dry-run ops
  applied through the editor's undoable edit queue), delete (moved aside, not destroyed),
  "Ask the agent" anchored to the take.
- **Assigning**: library one-shot (the editor's sound browser), a starter kit laid out
  like a drum machine (kick Z, snare/clap X, hats V/B; hats share choke group 1), "Slice
  to pads" from the source view's region or from a chop (per beat, half beat or at the
  transients; slices share choke group 2), "From a track" (a drum track's lanes), "Notes
  from an instrument" (the song key's scale on the middle row, gate mode).
- **Measure**: `node scripts/pads-probe.mjs <url> <dir> shots|latency|burst`.
  Headless Chromium on this laptop (no audio device, so `outputLatency` is synthetic):
  key event → `src.start()` p50 0.4 ms, p95 0.9 ms, max 1.6 ms; burst of 16th notes at 140
  BPM, three keys at once for 4 bars: 192/192 key events scheduled, worst 2.5 ms.
- **Not measurable here**: real keyboard scan/ghosting (the UI warns that many laptop
  keyboards drop some 3-key combinations), real device output latency, Bluetooth.
