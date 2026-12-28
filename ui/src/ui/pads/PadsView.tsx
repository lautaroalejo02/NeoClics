// The Pads panel of the Arrangement view (WP17): a 3x8 pad grid on the computer
// keyboard (by physical key), mouse and multi-touch; banks; the recorder
// (loop overdub / count-in, metronome, quantise); takes; the latency
// indicator and calibration. Pads light from the key handler directly (no
// React on the audio path); this component only renders state.

import { useEffect, useMemo, useState } from "react";
import { useEditor, useEditorStore } from "../../editor/react";
import { trackKind, type SongJson } from "../../editor/song";
import { capLabel, ROWS } from "../../pads/keymap";
import { GRID_LABEL, type PadJson, type QuantizeGrid, type QuantizeJson } from "../../pads/model";
import { usePads, usePadsStore } from "../../pads/react";
import type { TakeSummary } from "../../pads/store";
import { useApp, useStore } from "../../state/react";
import * as I from "../icons";
import { SoundBrowser } from "../editor/Inspector";
import { laneSoundLabel } from "../../editor/labels";

const GRIDS: QuantizeGrid[] = ["off", "1/16", "1/8", "1/8t", "1/16t"];

export function PadsPanel() {
  const pads = usePadsStore();
  const status = usePads((s) => s.status);
  const error = usePads((s) => s.error);
  const on = usePads((s) => s.on);
  const [help, setHelp] = useState(false);
  const [calib, setCalib] = useState(false);
  useEffect(() => {
    void pads.init();
  }, [pads]);
  if (status === "unsupported") return <div className="card pads-panel muted">This server has no pads (update muestra).</div>;
  if (status === "error") return <div className="card pads-panel" role="alert">{error}</div>;
  return (
    <section className={`card pads-panel ${on ? "on" : "off"}`} aria-label="Pads" data-testid="pads-panel">
      <PadsBar onHelp={() => setHelp(!help)} onCalib={() => setCalib(true)} />
      {help && <PadsHelp />}
      <div className="pads-body">
        <PadGrid />
        <PadEditor />
      </div>
      <Takes />
      {calib && <Calibration onClose={() => setCalib(false)} />}
    </section>
  );
}

function PadsBar({ onHelp, onCalib }: { onHelp: () => void; onCalib: () => void }) {
  const pads = usePadsStore();
  const on = usePads((s) => s.on);
  const banks = usePads((s) => s.banks);
  const rec = usePads((s) => s.rec);
  const metronome = usePads((s) => s.metronome);
  const countIn = usePads((s) => s.countIn);
  const q = usePads((s) => s.quantize);
  const lat = usePads((s) => s.latency);
  const loop = useEditor((s) => s.loop);
  useEffect(() => {
    const id = setInterval(() => pads.refreshLatency(), 2000);
    return () => clearInterval(id);
  }, [pads]);
  const recLabel = rec.phase === "countin" ? "Count-in…" : rec.phase === "recording" ? `Recording${loop ? ` · pass ${rec.cycle}` : ""} · ${rec.events}` : "Record";
  return (
    <div className="pads-bar" role="toolbar" aria-label="Pads">
      <button type="button" className={`btn small pads-power ${on ? "primary" : ""}`} aria-pressed={on} onClick={() => pads.setOn(!on)} data-testid="pads-power" title={on ? "The keyboard plays the pads (Esc turns it off)" : "Turn on the keyboard for the pads"}>
        <span className={`dot ${on ? "ok" : ""}`} /> Keyboard {on ? "ON" : "OFF"}
      </button>
      <span className="seg" role="group" aria-label="Banks">
        {banks.banks.map((b, i) => (
          <button key={b.id} type="button" className="btn small" aria-pressed={b.id === banks.active_bank} onClick={() => pads.setBank(i)} title={`${b.name} (key ${i + 1})`} data-testid={`pads-bank-${b.id}`}>
            {b.id.toUpperCase()}
          </button>
        ))}
      </span>
      <button type="button" className={`btn small pads-rec ${rec.phase !== "idle" ? "recording" : ""}`} onClick={() => void pads.toggleRecord()} data-testid="pads-rec" title={loop ? "Record over the loop: every pass adds (Enter)" : "Record (Enter). With the transport stopped, it counts in before starting"}>
        <span className="rec-dot" aria-hidden="true" /> {recLabel}
      </button>
      <button type="button" className="btn small" onClick={() => void pads.undoPass()} title="Undo last pass (⌫)" disabled={rec.phase === "idle" && !pads.state.selectedTake}>
        ↶ Pass
      </button>
      <label className="pads-opt" title="Metronome (0)">
        <input type="checkbox" checked={metronome} onChange={(e) => pads.setMetronome(e.target.checked)} /> Metronome
      </label>
      <label className="pads-opt" title="Count-in before recording with the transport stopped">
        Count-in
        <select value={countIn} onChange={(e) => pads.setCountIn(Number(e.target.value) as 0 | 1 | 2)} data-testid="pads-countin">
          <option value={0}>no</option>
          <option value={1}>1 bar</option>
          <option value={2}>2 bars</option>
        </select>
      </label>
      <QuantizeControls value={q} onChange={(v) => pads.setQuantize(v)} label="Quantize new takes" />
      <span className="ed-spacer" />
      <button type="button" className={`pill lat-${lat.level}`} onClick={onCalib} title={latencyTitle(lat)} data-testid="pads-latency">
        <span className={`dot ${lat.level === "ok" ? "ok" : lat.level === "warn" ? "warn" : "err"}`} /> {Math.round(lat.outputMs + lat.baseMs)} ms{lat.calibratedMs != null ? " · calibrated" : ""}
      </button>
      <button type="button" className="icon-btn" onClick={onHelp} aria-label="Pads help" title="How to play them">
        ?
      </button>
      {lat.level === "bad" && (
        <p className="pads-warn" role="status">
          {lat.text}
        </p>
      )}
    </div>
  );
}

function latencyTitle(l: ReturnType<typeof usePadsStore>["state"]["latency"]): string {
  return [
    l.text,
    `Output (outputLatency): ${l.outputMs} ms · base: ${l.baseMs} ms · delay of the backing through the limiter: ${l.busMs} ms`,
    l.schedP50 != null ? `Key → scheduled sound: median ${l.schedP50} ms, p95 ${l.schedP95} ms, max ${l.schedMax} ms` : "Play a few pads to measure key → sound.",
    l.calibratedMs != null ? `Calibration of this output: ${l.calibratedMs} ms` : "Not calibrated: click to calibrate.",
  ].join("\n");
}

export function QuantizeControls({ value, onChange, label }: { value: QuantizeJson; onChange: (q: QuantizeJson) => void; label: string }) {
  return (
    <span className="pads-q" role="group" aria-label={label}>
      <select value={value.grid} onChange={(e) => onChange({ ...value, grid: e.target.value as QuantizeGrid })} aria-label="Quantize grid" data-testid="pads-q-grid">
        {GRIDS.map((g) => (
          <option key={g} value={g}>
            {g === "off" ? "Free" : `Quant. ${GRID_LABEL[g]}`}
          </option>
        ))}
      </select>
      {value.grid !== "off" && (
        <>
          <label title="Strength: how close each hit is pulled to the grid">
            <input type="range" min={0} max={100} step={5} value={Math.round(value.strength * 100)} onChange={(e) => onChange({ ...value, strength: Number(e.target.value) / 100 })} aria-label="Quantize strength" />
            <span className="mono">{Math.round(value.strength * 100)}%</span>
          </label>
          {(value.grid === "1/16" || value.grid === "1/8") && (
            <label title="Swing: delays the off-beats (100% = triplet)">
              sw
              <input type="range" min={0} max={100} step={5} value={Math.round(value.swing * 100)} onChange={(e) => onChange({ ...value, swing: Number(e.target.value) / 100 })} aria-label="Swing" />
              <span className="mono">{Math.round(value.swing * 100)}%</span>
            </label>
          )}
        </>
      )}
    </span>
  );
}

function PadsHelp() {
  return (
    <div className="pads-help small-text">
      <p>
        <b>Play:</b> the three letter rows (Z…, A…, Q…) are the pads, by position: it works the same on QWERTY, AZERTY or QWERTZ keyboards. <kbd>⇧</kbd> while playing = accent (louder). Also with the mouse or with several fingers on the screen.
      </p>
      <p>
        <kbd>1</kbd>–<kbd>4</kbd> bank · <kbd>Space</kbd> play/pause · <kbd>Enter</kbd> record/stop · <kbd>⌫</kbd> undo last pass · <kbd>0</kbd> metronome · <kbd>Esc</kbd> turns off the pads keyboard (the editor shortcuts come back).
      </p>
      <p>
        <b>Record:</b> with a loop set, every pass adds what you play (like a looper). Stopped, it counts in 1 or 2 bars and starts. What you play is stored as played in the take; the quantization can be changed later without losing what you played.
      </p>
      <p className="muted">
        Careful: many laptop keyboards do not register 3 or more keys pressed at once in certain combinations (“ghosting”). If a hit does not sound, try other keys for that pad or play on the screen. Bluetooth headphones add a lot of delay: to play in time use a cable or the speakers.
      </p>
    </div>
  );
}

function PadGrid() {
  const pads = usePadsStore();
  const banks = usePads((s) => s.banks);
  const selected = usePads((s) => s.selected);
  const missing = usePads((s) => s.missing);
  const layout = usePads((s) => s.layout);
  const bank = banks.banks.find((b) => b.id === banks.active_bank) ?? banks.banks[0];
  const byKey = useMemo(() => new Map(bank.pads.map((p) => [p.key, p])), [bank]);
  return (
    <div className="pad-grid" role="group" aria-label={`${bank.name} pads`} data-testid="pad-grid">
      {ROWS.map((row, ri) => (
        <div className="pad-row" key={ri}>
          {row.map((code) => {
            const p = byKey.get(code);
            return (
              <button
                key={code}
                type="button"
                ref={(el) => pads.registerPad(code, el)}
                className={`pad ${p ? "" : "empty"} ${selected === code ? "sel" : ""} ${p && missing.includes(code) ? "loading" : ""}`}
                style={p?.color ? ({ "--pad": p.color } as React.CSSProperties) : undefined}
                data-testid={`pad-${code}`}
                aria-label={`${capLabel(code, layout)}: ${p ? p.name : "empty"}`}
                onPointerDown={(e) => {
                  e.preventDefault();
                  (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
                  pads.select(code);
                  if (p) pads.press(code, e.shiftKey, e.timeStamp);
                }}
                onPointerUp={(e) => p && pads.release(code, e.timeStamp)}
                onPointerCancel={(e) => p && pads.release(code, e.timeStamp)}
                onContextMenu={(e) => e.preventDefault()}
              >
                <kbd className="cap">{capLabel(code, layout)}</kbd>
                <span className="pname">{p ? p.name : "+"}</span>
                {p && (
                  <span className="pmeta">
                    {p.mode === "gate" ? "hold" : ""}
                    {p.choke ? ` · choke ${p.choke}` : ""}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}

function PadEditor() {
  const pads = usePadsStore();
  const editor = useEditorStore();
  const store = useStore();
  const selected = usePads((s) => s.selected);
  usePads((s) => s.banks);
  const song = useEditor((s) => s.song);
  const [mode, setMode] = useState<"none" | "library" | "kit" | "slice" | "track" | "scale">("none");
  const p = selected ? pads.padAt(selected) : undefined;
  const audition = (uri: string) => void editor.soundBuffer({ sample: uri }).then((b) => b && editor.engine.playOneShot(b));
  if (!song) return null;
  return (
    <div className="pad-editor" data-testid="pad-editor">
      <div className="insp-row wrap">
        <span className="small-text muted">Load into the bank:</span>
        <button type="button" className="btn small" aria-pressed={mode === "kit"} onClick={() => setMode(mode === "kit" ? "none" : "kit")} data-testid="pads-kit">
          A whole kit
        </button>
        <button type="button" className="btn small" aria-pressed={mode === "slice"} onClick={() => setMode(mode === "slice" ? "none" : "slice")} data-testid="pads-slice">
          Slice a chop
        </button>
        <button type="button" className="btn small" aria-pressed={mode === "track"} onClick={() => setMode(mode === "track" ? "none" : "track")} data-testid="pads-from-track">
          From a track
        </button>
        <button type="button" className="btn small" aria-pressed={mode === "scale"} onClick={() => setMode(mode === "scale" ? "none" : "scale")}>
          Notes from an instrument
        </button>
      </div>
      {mode === "kit" && <KitPicker onDone={() => setMode("none")} />}
      {mode === "slice" && <ChopSlicer song={song} onDone={() => setMode("none")} />}
      {mode === "track" && (
        <TrackPicker song={song} kind="pattern" label="Build pads from" onPick={(id) => {
          const n = pads.fromTrack(song, id);
          store.toast(`Loaded ${n} sounds from “${id}” into the pads.`, "ok", undefined, 2500);
          setMode("none");
        }} />
      )}
      {mode === "scale" && (
        <TrackPicker song={song} kind="instrument" label={`${song.meta.key} scale on the middle row for`} onPick={(id) => {
          const n = pads.scalePads(song, id);
          store.toast(n ? `Loaded ${n} notes from ${id} (${song.meta.key} scale) into the A–K row.` : "That track is not an instrument.", n ? "ok" : "warn", undefined, 3000);
          setMode("none");
        }} />
      )}
      {selected && !p && mode === "none" && (
        <div>
          <p className="small-text">Pad {selected.replace("Key", "")} is empty: pick a sound from the library.</p>
          <SoundBrowser lane="kick" current="" onAudition={(s) => audition(s)} onPick={(ref) => pads.assignSample(selected, ref)} />
        </div>
      )}
      {p && mode === "none" && <PadFields pad={p} />}
      {!selected && mode === "none" && <p className="muted small-text">Tap a pad to edit it. An empty pad is filled from the library; or load a kit, slice a chop or copy a whole track.</p>}
    </div>
  );
}

function PadFields({ pad }: { pad: PadJson }) {
  const pads = usePadsStore();
  const editor = useEditorStore();
  const [browse, setBrowse] = useState(false);
  const [ask, setAsk] = useState("");
  const set = (patch: Partial<PadJson>) => pads.setPad(pad.key, patch);
  const audition = (uri: string) => void editor.soundBuffer({ sample: uri }).then((b) => b && editor.engine.playOneShot(b));
  const sound = pad.note ? `notes ${pad.note.pitches.join(", ")} of ${pad.note.track}` : laneSoundLabel({ sample: pad.sample, slice: pad.slice });
  return (
    <div className="pad-fields">
      <div className="insp-row">
        <input className="pad-name" value={pad.name} onChange={(e) => set({ name: e.target.value.slice(0, 40) || pad.name })} aria-label="Pad name" />
        <input type="color" value={pad.color ?? "#7aa2ff"} onChange={(e) => set({ color: e.target.value })} aria-label="Pad color" />
        <button type="button" className="btn small ghost" onClick={() => pads.clearPad(pad.key)}>
          Clear
        </button>
      </div>
      <p className="mono small-text ellip" title={pad.sample ?? ""}>
        {sound}
      </p>
      {!pad.note && (
        <button type="button" className="btn small" onClick={() => setBrowse(!browse)} aria-expanded={browse}>
          Change sound
        </button>
      )}
      {browse && <SoundBrowser lane={pad.lane ?? pad.name} current={pad.sample ?? ""} onAudition={(s) => audition(s)} onPick={(ref) => { pads.assignSample(pad.key, ref, pad.name); setBrowse(false); }} />}
      <div className="pad-knobs">
        <Range label="Volume" unit="dB" min={-24} max={12} step={0.5} value={pad.gain_db ?? 0} onChange={(v) => set({ gain_db: v })} />
        <Range label="Pan" min={-1} max={1} step={0.05} value={pad.pan ?? 0} onChange={(v) => set({ pan: v })} />
        <Range label="Tuning" unit="st" min={-24} max={24} step={1} value={pad.pitch_semitones ?? 0} onChange={(v) => set({ pitch_semitones: v })} />
        <Range label="Normal velocity" unit="%" min={5} max={100} step={5} value={Math.round((pad.velocity ?? 0.8) * 100)} onChange={(v) => set({ velocity: v / 100 })} />
        <Range label="Accent (⇧)" unit="%" min={5} max={100} step={5} value={Math.round((pad.accent ?? 1) * 100)} onChange={(v) => set({ accent: v / 100 })} />
      </div>
      <div className="insp-row wrap">
        <label className="pads-opt">
          <input type="checkbox" checked={!!pad.reverse} onChange={(e) => set({ reverse: e.target.checked })} disabled={!!pad.note} /> Reversed
        </label>
        <label className="pads-opt" title="Hold: it sounds while you press (how long is recorded)">
          <input type="checkbox" checked={pad.mode === "gate"} onChange={(e) => set({ mode: e.target.checked ? "gate" : "oneshot" })} /> Hold to sound
        </label>
        <label className="pads-opt" title="Pads in the same group cut each other off (open/closed hi-hat, slices)">
          Choke group
          <select value={pad.choke ?? 0} onChange={(e) => set({ choke: Number(e.target.value) || null })}>
            <option value={0}>none</option>
            {[1, 2, 3, 4, 5, 6, 7, 8].map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="insp-row wrap">
        <input value={ask} onChange={(e) => setAsk(e.target.value)} placeholder="Ask the agent something about this pad" aria-label="Request to the agent about the pad" className="take-ask" />
        <button type="button" className="btn small" disabled={!ask.trim()} onClick={async () => {
          if (await editor.askAbout(ask, { label: `pad ${pad.name}`, pad: { bank: pads.bank().id, key: pad.key, name: pad.name } })) setAsk("");
        }}>
          Ask the agent
        </button>
      </div>
    </div>
  );
}

function Range({ label, unit, min, max, step, value, onChange }: { label: string; unit?: string; min: number; max: number; step: number; value: number; onChange: (v: number) => void }) {
  const [drag, setDrag] = useState<number | null>(null);
  const v = drag ?? value;
  const commit = () => {
    if (drag != null && drag !== value) onChange(drag);
    setDrag(null);
  };
  return (
    <label className="insp-field">
      <span>{label}</span>
      <input type="range" min={min} max={max} step={step} value={v} onChange={(e) => setDrag(Number(e.target.value))} onPointerUp={commit} onKeyUp={commit} onBlur={commit} aria-label={label} />
      <span className="mono">
        {+v.toFixed(2)}
        {unit ? ` ${unit}` : ""}
      </span>
    </label>
  );
}

function KitPicker({ onDone }: { onDone: () => void }) {
  const store = useStore();
  const pads = usePadsStore();
  const [kits, setKits] = useState<{ name: string; description: string; available: boolean }[] | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    void store.client
      .tool<{ kits: { name: string; description: string; available: boolean }[] }>("library_kits", {})
      .then((r) => setKits(r.kits ?? []))
      .catch(() => setKits([]));
  }, [store]);
  if (!kits) return <p className="muted small-text">Looking for kits…</p>;
  if (!kits.length) return <p className="muted small-text">No starter kits found in the library.</p>;
  return (
    <ul className="pads-list">
      {kits.map((k) => (
        <li key={k.name}>
          <span className="ellip" title={k.description}>
            <b>{k.name}</b> <span className="muted small-text">{k.description.slice(0, 90)}</span>
          </span>
          <button type="button" className="btn small" disabled={busy || !k.available} data-testid={`pads-kit-${k.name}`} onClick={async () => {
            setBusy(true);
            try {
              const n = await pads.dropKit(k.name);
              store.toast(`Kit ${k.name}: ${n} sounds in the bank (kick, snare, hats on the bottom row).`, "ok", undefined, 2500);
              onDone();
            } catch (e) {
              store.toast(`Could not load the kit: ${String(e)}`, "warn");
            } finally {
              setBusy(false);
            }
          }}>
            Load
          </button>
        </li>
      ))}
    </ul>
  );
}

export function SliceOptions({ onSlice, busy }: { onSlice: (by: "beat" | "half" | "transients", speed: "project" | "source") => void; busy: boolean }) {
  const [by, setBy] = useState<"beat" | "half" | "transients">("beat");
  const [speed, setSpeed] = useState<"project" | "source">("project");
  return (
    <span className="insp-row wrap">
      <select value={by} onChange={(e) => setBy(e.target.value as typeof by)} aria-label="How to slice" data-testid="slice-by">
        <option value="beat">one pad per beat</option>
        <option value="half">one pad per half beat</option>
        <option value="transients">at every hit (transients)</option>
      </select>
      <select value={speed} onChange={(e) => setSpeed(e.target.value as typeof speed)} aria-label="Speed">
        <option value="project">at the project tempo (like the chop)</option>
        <option value="source">at the source speed</option>
      </select>
      <button type="button" className="btn small primary" disabled={busy} onClick={() => onSlice(by, speed)} data-testid="slice-go">
        Slice to pads
      </button>
    </span>
  );
}

function ChopSlicer({ song, onDone }: { song: SongJson; onDone: () => void }) {
  const pads = usePadsStore();
  const store = useStore();
  const chops = song.chops ?? [];
  const [chop, setChop] = useState(chops[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const selected = usePads((s) => s.selected);
  if (!chops.length) return <p className="muted small-text">The song has no chops. Open a source (in the editor) and mark a region: “Slice to pads”.</p>;
  return (
    <div className="insp-row wrap">
      <select value={chop} onChange={(e) => setChop(e.target.value)} aria-label="Chop" data-testid="slice-chop">
        {chops.map((c) => (
          <option key={c.id} value={c.id}>
            {c.id} ({c.length_beats} beats)
          </option>
        ))}
      </select>
      <SliceOptions busy={busy} onSlice={async (by, speed) => {
        setBusy(true);
        try {
          const n = await pads.sliceToPads({ chop }, by, speed, selected ?? undefined, chop);
          store.toast(`Sliced ${chop} into ${n} pads (each one cuts off the previous).`, "ok", undefined, 2500);
          onDone();
        } catch (e) {
          store.toast(`Could not slice: ${String(e)}`, "warn");
        } finally {
          setBusy(false);
        }
      }} />
    </div>
  );
}

function TrackPicker({ song, kind, label, onPick }: { song: SongJson; kind: "pattern" | "instrument"; label: string; onPick: (id: string) => void }) {
  const tracks = (song.tracks ?? []).filter((t) => trackKind(t) === kind && (kind !== "instrument" || !t.midi));
  if (!tracks.length) return <p className="muted small-text">{kind === "pattern" ? "There are no drum tracks." : "There are no instruments with notes (the ones that read a MIDI file do not work)."}</p>;
  return (
    <div className="insp-row wrap">
      <span className="small-text">{label}:</span>
      {tracks.map((t) => (
        <button key={t.id} type="button" className="btn small" onClick={() => onPick(t.id)} data-testid={`pads-track-${t.id}`}>
          {t.id}
        </button>
      ))}
    </div>
  );
}

function Takes() {
  const pads = usePadsStore();
  const takes = usePads((s) => s.takes);
  const selected = usePads((s) => s.selectedTake);
  const auditioning = usePads((s) => s.auditioning);
  const notice = usePads((s) => s.notice);
  if (!takes.length)
    return (
      <div className="pads-takes muted small-text">
        {notice ?? "You have not recorded anything yet. Set a loop (L) and press Enter: what you play is saved as a take."}
      </div>
    );
  return (
    <div className="pads-takes" data-testid="pads-takes">
      <h3 className="small-text">Takes</h3>
      <ul className="pads-list">
        {[...takes].reverse().map((t) => (
          <li key={t.id} className={selected === t.id ? "sel" : ""} data-testid={`take-${t.id}`}>
            <button type="button" className="icon-btn" onClick={() => (auditioning === t.id ? pads.stopAudition() : void pads.audition(t.id))} aria-label={auditioning === t.id ? "Stop listening" : `Listen to ${t.name} over the backing`} title="Listen over the backing" data-testid={`take-play-${t.id}`}>
              {auditioning === t.id ? <I.Pause size={14} /> : <I.Play size={14} />}
            </button>
            <button type="button" className="take-name" onClick={() => pads.selectTake(selected === t.id ? null : t.id)}>
              <b>{t.name}</b>
              <span className="muted small-text">
                {" "}
                {plural(t.n_events, "hit", "hits")} · {t.loop_beats ? `${+(t.loop_beats / 4).toFixed(2)}-bar loop` : plural(Math.ceil(t.length_beats / 4), "bar", "bars")}
                {t.quantize.grid !== "off" ? ` · ${GRID_LABEL[t.quantize.grid]}` : ""}
                {t.status === "recording" ? " · recording" : ""}
                {t.commits ? ` · used ${t.commits}×` : ""}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {selected && <TakeDetail key={selected} take={takes.find((t) => t.id === selected)} />}
    </div>
  );
}

function TakeDetail({ take }: { take: TakeSummary | undefined }) {
  const pads = usePadsStore();
  const editor = useEditorStore();
  const song = useEditor((s) => s.song);
  const [name, setName] = useState(take?.name ?? "");
  const [target, setTarget] = useState<"new_track" | "track">("new_track");
  const drumTracks = (song?.tracks ?? []).filter((t) => trackKind(t) === "pattern");
  const [track, setTrack] = useState(drumTracks[0]?.id ?? "");
  const startBar = take ? Math.floor(take.origin_beat / 4) + 1 : 1;
  const [atBar, setAtBar] = useState(startBar);
  const [how, setHow] = useState<"repeat" | "until">("repeat");
  const [repeat, setRepeat] = useState(1);
  const [until, setUntil] = useState((song?.meta.length_bars ?? 8) + 1);
  const [ask, setAsk] = useState("");
  if (!take || !song) return null;
  return (
    <div className="take-detail" data-testid="take-detail">
      <div className="insp-row wrap">
        <input value={name} onChange={(e) => setName(e.target.value)} onBlur={() => name !== take.name && void pads.renameTake(take.id, name)} aria-label="Take name" className="pad-name" />
        <QuantizeControls value={take.quantize} onChange={(q) => void pads.setTakeQuantize(take.id, q)} label="Quantization of this take" />
        <button type="button" className="btn small ghost" onClick={() => void pads.deleteTake(take.id)}>
          Delete
        </button>
      </div>
      <div className="insp-row wrap take-use">
        <b className="small-text">Use in the song:</b>
        <select value={target} onChange={(e) => setTarget(e.target.value as typeof target)} aria-label="Destination" data-testid="take-target">
          <option value="new_track">on a new pads track</option>
          {drumTracks.length > 0 && <option value="track">added to a drum track</option>}
        </select>
        {target === "track" && (
          <select value={track} onChange={(e) => setTrack(e.target.value)} aria-label="Drum track">
            {drumTracks.map((t) => (
              <option key={t.id} value={t.id}>
                {t.id}
              </option>
            ))}
          </select>
        )}
        <label className="pads-opt">
          from bar <input type="number" min={1} max={song.meta.length_bars} value={atBar} onChange={(e) => setAtBar(Math.max(1, Math.min(song.meta.length_bars, Number(e.target.value) || 1)))} data-testid="take-at-bar" />
        </label>
        <select value={how} onChange={(e) => setHow(e.target.value as typeof how)} aria-label="How many times">
          <option value="repeat">repeated</option>
          <option value="until">looped until bar</option>
        </select>
        {how === "repeat" ? (
          <label className="pads-opt">
            <input type="number" min={1} max={256} value={repeat} onChange={(e) => setRepeat(Math.max(1, Number(e.target.value) || 1))} data-testid="take-repeat" /> {repeat === 1 ? "time" : "times"}
          </label>
        ) : (
          <input type="number" min={atBar + 1} max={song.meta.length_bars + 1} value={until} onChange={(e) => setUntil(Number(e.target.value) || atBar + 1)} aria-label="Until bar" />
        )}
        <button type="button" className="btn small primary" data-testid="take-commit" onClick={() => void pads.commit(take.id, { target, track: target === "track" ? track : undefined, at_bar: atBar, ...(how === "repeat" ? { repeat } : { until_bar: until }) })}>
          Add to song
        </button>
      </div>
      <div className="insp-row wrap">
        <input value={ask} onChange={(e) => setAsk(e.target.value)} placeholder="Ask the agent something about this take (e.g. clean up the rhythm)" aria-label="Request to the agent about the take" className="take-ask" />
        <button type="button" className="btn small" disabled={!ask.trim()} onClick={async () => {
          if (await editor.askAbout(ask, { label: `take ${take.name}`, take: take.id })) setAsk("");
        }}>
          Ask the agent
        </button>
      </div>
    </div>
  );
}

function Calibration({ onClose }: { onClose: () => void }) {
  const pads = usePadsStore();
  const calib = usePads((s) => s.calib);
  const lat = usePads((s) => s.latency);
  const dark = useApp((s) => s.theme);
  void dark;
  return (
    <div className="overlay pads-overlay-ok" onClick={onClose}>
      <div className="dialog pads-calib" role="dialog" aria-modal="true" aria-label="Calibrate the delay" onClick={(e) => e.stopPropagation()}>
        <h2>Audio delay</h2>
        <p className="small-text">{lat.text}</p>
        <ul className="small-text mono">
          <li>Browser output (outputLatency): {lat.outputMs} ms · base: {lat.baseMs} ms</li>
          <li>Key → scheduled sound: {lat.schedP50 != null ? `${lat.schedP50} ms (p95 ${lat.schedP95} ms)` : "play a few pads to measure it"}</li>
          <li>Calibration of this output: {lat.calibratedMs != null ? `${lat.calibratedMs} ms` : "none"}</li>
        </ul>
        <p className="small-text">
          Calibrate: you will hear 16 clicks. Press <kbd>Space</kbd> (or the button) right on each click, as if you were playing. I measure how late what you hear arrives and subtract it when recording, so every hit lands where you played it. It is saved for this audio output (if you change headphones, calibrate again).
        </p>
        {calib.phase === "running" ? (
          <button type="button" className="btn primary calib-tap" onPointerDown={(e) => pads.calibTap(e.timeStamp)} data-testid="calib-tap">
            Now! ({calib.taps}/{calib.total})
          </button>
        ) : (
          <div className="insp-row">
            <button type="button" className="btn primary" onClick={() => { pads.setOn(true); pads.startCalibration(); }} data-testid="calib-start">
              Start
            </button>
            {lat.calibratedMs != null && (
              <button type="button" className="btn small ghost" onClick={() => pads.resetCalibration()}>
                Forget the calibration
              </button>
            )}
            <button type="button" className="btn small" onClick={onClose}>
              Close
            </button>
          </div>
        )}
        {calib.phase === "done" && (
          <p className="small-text" role="status">
            Done: {calib.resultMs} ms (spread ±{calib.spreadMs} ms over {calib.taps} taps). {(calib.spreadMs ?? 0) > 30 ? "You varied quite a bit: repeat it if you can." : ""}
          </p>
        )}
        {calib.phase === "failed" && <p className="small-text" role="status">Not enough taps close to the clicks. Try again.</p>}
      </div>
    </div>
  );
}

function plural(n: number, one: string, many: string): string {
  return `${+n.toFixed(2)} ${n === 1 ? one : many}`;
}
