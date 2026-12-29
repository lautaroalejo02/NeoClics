# Muestra

A music studio for making songs **the way you write code**: you say what you
want in your own words, a coding agent (Claude Code, Codex or whichever you
use) edits a `song.yaml`, renders versions and explains what changed; you
listen in the browser, compare versions, comment at the exact second, and the
agent carries on. Muestra calls no language model of its own: the brain is the
agent you already pay for.

What it does: imports a record, separates stems (drums, bass, vocals, other),
detects tempo, bars and sections, proposes loops cut on downbeats, builds the
song from samples in your library, instruments (Surge XT, SFZ) and effects,
renders mix + stems, versions everything in git with a musical diff, and gives
the agent "ears": metrics that flag clicks, a sidechain that does not pump, a
kick that clashes with the bass, out-of-tune parts, loudness.

In the browser you also get an arrangement editor that plays and edits the
working song directly, and performance pads to play sounds from the computer
keyboard and record takes over the track.

Everything the product says is in English: the UI, the musical diff, the ears
findings and tool messages. You can still talk to the agent in any language.
The agent skill (`skills/muestra/`) and the original specification,
[docs/spec.md](docs/spec.md), are still written in Spanish.

## Install (once)

Works on Windows and macOS. You need [uv](https://docs.astral.sh/uv/), git,
ffmpeg and Node.js 20 or newer.

1. **Tools.** Windows (PowerShell):
   `winget install astral-sh.uv Git.Git Gyan.FFmpeg OpenJS.NodeJS.LTS`.
   macOS: `brew install uv git ffmpeg node`. Open a new terminal afterwards.
2. **The code.** `git clone <this-repo-url> Muestra` and `cd Muestra`.
3. **Python and dependencies.** `uv sync --extra separation`
   (without `--extra separation` everything is installed except stem
   separation, which is the heavy part; model weights download by themselves
   the first time).
4. **The UI.** `cd ui`, `npm ci`, `npm run build`, `cd ..`.
5. **Your first project.** `uv run muestra project create --name my-song --dir <your-songs-folder>`.
6. **Check.** `uv run muestra doctor --project <your-songs-folder>/my-song`
   (see below).
7. **Connect your agent.** `uv run muestra agent-setup --project <...>/my-song --write <folder-where-your-agent-runs>`
   and add the Muestra skill to that folder (see "Connecting an agent").
8. **Open the studio.** `uv run muestra serve --project <...>/my-song --open`.

The sample library lives in `Documents/MuestraLibrary` (found automatically;
for another folder set the `MUESTRA_LIBRARY` variable or `[library] roots` in
`muestra.toml`). After adding samples, index it once:
`uv run muestra library index --project <...>/my-song`.

On Windows, prefer paths with `/` (`C:/Music/record.mp3`): every tool accepts
both separators. Save `song.yaml` as UTF-8.

## `muestra doctor`

Checks everything without downloading anything or opening plugins, and for
each missing piece says **exactly what is missing and the command that fixes
it**:

```text
OK       git: C:\Program Files\Git\cmd\git.exe
OPTIONAL ffmpeg: ffmpeg is installed at ...\ffmpeg.exe but is not on this terminal's PATH (the PATH
         changed after the terminal started). Needed for m4a/aac imports; aiff/flac/mp3/ogg/wav decode without it.
         Fix: Open a new terminal, or set MUESTRA_FFMPEG="...\ffmpeg.exe".
OK       python-core: Core packages installed (server, MCP, effects, beat tracking).
OPTIONAL python-separation: Stem separation is not installed (source.separate will fail; everything else works). ...
         Fix: uv sync --extra separation   (run in the Muestra checkout: cd "...\Muestra")
OK       model:htdemucs: C:\Users\you\.cache\demucs-infer\955717e8-8726e21a.th
MISSING  ui: The listening UI is not built.
         Fix: cd "...\Muestra\ui" && npm ci && npm run build   (needs Node.js 20+)
OK       library:C:\Users\you\Documents\MuestraLibrary: ... (indexed)
OK       plugin:slap-bass: ...\Surge XT.vst3\Contents\x86_64-win\Surge XT.vst3
OK       plugin:rhodes: ...\MuestraLibrary\instruments\jrhodes\muestra-rhodes.sfz
```

`MISSING` = something central does not work; `OPTIONAL` = an optional part
(for example, without stem separation everything else works). It exits with
code 1 if anything is `MISSING`.

## Connecting an agent

`uv run muestra agent-setup --project <song>` prints the exact configuration
for your machine (absolute paths, the right `uv`). With `--write <folder>` it
also writes `.mcp.json` (Claude Code) and `.codex/config.toml` (Codex) **in
that folder**, without touching your global configuration. Details in
[docs/agents.md](docs/agents.md).

**The skill.** What the agent needs to know (the workflow, the future funk
recipe, how to write `song.yaml`, how to read the "ears", how to translate
what you say) is in the skill [`skills/muestra/`](skills/muestra/SKILL.md);
how to install it in Claude Code, Codex or another agent:
[docs/skill.md](docs/skill.md). Without the skill, the MCP server still hands
the agent a short guide (`muestra_guide`).

- **Claude Code.** Open `claude` in the folder where `.mcp.json` was written,
  approve the `muestra` server and check `/mcp`. Separating a whole record
  takes minutes (4–6.5 for a 3–4 min song on the reference laptop): the server
  reports progress, and if your Claude Code cuts long tools short, raise its
  limit with the `MCP_TOOL_TIMEOUT` variable (milliseconds, for example
  `1800000`) before opening it.
- **Codex.** Use the `[mcp_servers.muestra]` block that `agent-setup` prints
  (in `~/.codex/config.toml` or in the trusted workspace's
  `.codex/config.toml`). It already sets `tool_timeout_sec = 1800`: without
  it, Codex cuts off at 60 s and separation never finishes.
- **Any MCP client.** stdio server: command `uv`, arguments
  `run --directory <Muestra> muestra mcp --project <song>`. Ask the agent to
  call `muestra_guide` first.
- **No MCP, terminal only.** The same tools are commands:
  `uv run --directory <Muestra> muestra song validate --project <song>`,
  `... muestra render --project <song> --summary "..."`,
  `... muestra feedback read --project <song>`. Output is JSON when
  redirected; progress of long steps goes to stderr. `muestra tools` lists
  everything.

## Opening the studio (and from your phone)

`uv run muestra serve --project <song> --open` opens `http://127.0.0.1:8765`
(if the port is taken it picks another and prints it). Leave it open: when the
agent renders from another terminal, the new version shows up by itself.

To listen from your **phone** on the same Wi-Fi network:
`uv run muestra serve --project <song> --host 0.0.0.0`. The terminal prints an
address like `http://192.168.0.23:8765/?token=…`: open it as is on the phone
(the `token` is the key; it changes every time you start the server, and the
phone remembers it until then). From the phone you can listen, comment, rate
and pick chops; rendering, restoring or importing is done only from the
computer. Windows may ask for firewall permission the first time. Use it on a
network you trust (the connection is not encrypted).

The page has two views:

- **Arrangement** (the editor, the default): shows and plays the
  working `song.yaml`, not a render. A timeline with clips, drum step grids,
  piano roll and automation; an inspector with the real parameters of the
  selection and a library sound browser; a source view to create and adjust
  chops; undo/redo; "Ask the agent" anchored to whatever
  is selected. `F` renders a draft of the current state.
- **Listen to versions** (the listening room): space bar to play, `S` to jump
  between A and B at the same position, `M` to comment at the point that is
  playing, mute/solo per track (uses the stems, no re-render), like /
  dislike, and the Ears tab with the alarms the agent is going to
  read.

**Pads.** `K` in the Arrangement view opens a 3×8 pad grid on the computer
keyboard (rows Z…, A…, Q…; 4 banks; mouse and touch also work). Assign library
one-shots, a starter kit, slices of a chop or source region, the lanes of a
drum track or the notes of an instrument, then play over the track. `Enter`
records a take over a loop or after a count-in; takes are kept as played,
quantising is non-destructive, and a take only enters the song when you (or
the agent, with `pads.commit`) place it. `Esc` gives the keyboard back to the
editor. See [ui/README.md](ui/README.md) for the full key map.

## First session

This is what it looks like from your side (the detail of what the agent does
is in the skill). You can talk to the agent in any language; Muestra's own
messages come back in English.

1. Put your record in any folder and tell the agent:
   *"Import `C:/Music/nos-siguen-pegando-abajo.wav` into my-song and check the grid"*.
   It calls `source.import` and **first `source.analyze` on the mix** (~20–30 s,
   no separation). It reports reliable and doubtful regions; a free intro or
   an irregular bar does not block the record. Listen to the clicks from
   `source.preview_grid` in the chosen region and confirm the downbeat;
   `source.regrid` lets you correct it. Then `source.separate` if stems are
   needed (minutes, cached afterwards); the grid stays valid without another
   analysis.
2. *"Make me a 16-bar future funk loop with the riff from the start"*. The
   agent looks for chop candidates (`source.find_chops`: each with a preview
   at the song's tempo, in the Chops tab), picks one and explains why (you can
   pick another yourself), writes `song.yaml` (the chop with filters and
   sidechain to the kick, drums from a library kit with `library.kits`, a bass
   from `plugins.list`), validates it and renders **v001**.
   *"The riff at 0:15"* is one call: `source.find_chops(at_s="0:15",
   length_beats=8)`. It uses the full analysis and reliable regions by
   default. Before writing a bass over a chop the agent can ask what it plays:
   `source.harmony(chop="c1")` returns the chord of every bar and the record's
   bass notes. Repeated bass lines are written as `phrases`.
3. Listen. Comment at the exact second (`M`), mark like / dislike.
4. *"More filtering in the intro, a fatter bass and the sample a semitone up"*.
   The agent reads your feedback, edits, renders **v002** and tells you the
   musical diff ("Pitched chop c1 up a semitone…"), which you also see
   under Versions.
5. A/B v001 and v002 with `S`. If you would rather go back:
   *"go back to v001"* (`versions.restore`); the next render starts from
   there.

Everything lives in the song's folder: `song.yaml` (the song),
`renders/vNNN/` (mix, stems, metadata, metrics), `feedback.jsonl` (what you
said), `pads/` (pad banks and takes) and a git repo where one version = one
commit. Deleting `renders/` loses nothing: `muestra render --version v001`
generates it again identically.

To try out a section: `muestra render --project <song> --draft --range-bars '[5,9]'`.
The draft shows up and plays in the UI, with no version, commit or tag.
`--analyze` adds ears; you can also ask for `ears.analyze(version=<draft_id>)`
afterwards. `versions.prune` proposes a clean-up without deleting;
`--no-dry-run` runs it, keeping the history and the protected versions.

There is an example song built end to end (a loop over "Tiger Rag", a 1928
public-domain recording) in `Documents/MuestraProjects/demo-e2e`: open it with
`uv run muestra serve --project <...>/demo-e2e --open`.

## Reference timings (Windows laptop, CPU)

| step | time |
|---|---|
| separate a 3–4 min song (htdemucs) | ~4–6.5 min in recent sessions; instant afterwards (cache) |
| analyse (tempo, bars, sections) | ~20–30 s |
| find chop candidates + previews | ~5 s |
| re-render 16 bars (validate + commit + audio + metadata + ears) | ~6.5 s over MCP; ~11 s with `muestra render` from the terminal (includes starting Python) |

## Development

```sh
uv sync --all-extras
uv run pytest                    # the whole repo (the slow real tests: MUESTRA_RUN_SLOW=1)
uv run ruff check && uv run ruff format --check
cd ui && npm run typecheck && npm run lint && npm test && npm run test:e2e && npm run test:e2e:real
uv run python -m muestra.schemas.export   # regenerate schemas/ after changing a model
```

Contracts: [docs/contracts.md](docs/contracts.md). Decisions:
[docs/decisions.md](docs/decisions.md). Per package: `docs/ingest.md`, `docs/harmony.md`,
`docs/render.md`, `docs/instruments.md`, `docs/library.md`, `docs/versions.md`,
`docs/ears.md`, `docs/server.md`, `docs/agents.md`, `ui/README.md`.
