import { useEffect, useMemo, useState, type ReactNode, type RefObject } from "react";
import { useApp, useStore } from "../../state/react";
import { changeNotes, setClip, setFxParam, setHitVelocity, setPass, setTrackField, type Edit } from "../../editor/actions";
import { round6, type Op } from "../../editor/ops";
import { useEditor, useEditorStore } from "../../editor/react";
import { beatLabel, laneName, selectionLabel, type Selection } from "../../editor/selection";
import { BEATS_PER_BAR, chopById, hitSound, noteName, patternHits, trackById, trackNotes, type FxJson, type SongJson, type SoundJson } from "../../editor/song";
import { laneSoundLabel } from "../../editor/labels";
import * as I from "../icons";

/** Numeric field with units; commits on Enter/blur (one undo step). */
function Num({ label, value, unit, min, max, step = 0.1, onCommit, testid, disabled }: { label: string; value: number | null | undefined; unit?: string; min?: number; max?: number; step?: number; onCommit: (v: number | null) => void; testid?: string; disabled?: boolean }) {
  const shown = value == null ? "" : String(round6(value));
  const [text, setText] = useState(shown);
  const [prev, setPrev] = useState(shown);
  if (prev !== shown) {
    // the song changed underneath (undo, agent): show the new value
    setPrev(shown);
    setText(shown);
  }
  const commit = () => {
    if (text.trim() === "") return onCommit(null);
    const v = Number(text.replace(",", "."));
    if (!Number.isFinite(v)) return setText(value == null ? "" : String(value));
    const c = Math.min(max ?? Infinity, Math.max(min ?? -Infinity, v));
    if (c !== value) onCommit(c);
    else setText(String(round6(c)));
  };
  return (
    <label className="insp-field">
      <span>{label}</span>
      <span className="insp-input">
        <input
          type="text"
          inputMode="decimal"
          value={text}
          disabled={disabled}
          onChange={(e) => setText(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === "Enter") (e.target as HTMLInputElement).blur();
            if (e.key === "ArrowUp" || e.key === "ArrowDown") {
              e.preventDefault();
              const v = (Number(text) || 0) + (e.key === "ArrowUp" ? step : -step) * (e.shiftKey ? 10 : 1);
              onCommit(Math.min(max ?? Infinity, Math.max(min ?? -Infinity, round6(v))));
            }
          }}
          data-testid={testid}
          aria-label={label}
        />
        {unit && <span className="unit">{unit}</span>}
      </span>
    </label>
  );
}

function Check({ label, value, onChange, testid }: { label: string; value: boolean; onChange: (v: boolean) => void; testid?: string }) {
  return (
    <label className="insp-check">
      <input type="checkbox" checked={value} onChange={(e) => onChange(e.target.checked)} data-testid={testid} />
      <span>{label}</span>
    </label>
  );
}

function Section({ title, children, extra }: { title: string; children: ReactNode; extra?: ReactNode }) {
  return (
    <section className="insp-sec">
      <h3>
        {title}
        {extra}
      </h3>
      {children}
    </section>
  );
}

export function Inspector({ askRef, onAudition, narrow, onClose }: { askRef: RefObject<HTMLTextAreaElement | null>; onAudition: (sound: string | SoundJson, gain?: number) => void; narrow: boolean; onClose: () => void }) {
  const editor = useEditorStore();
  const song = useEditor((s) => s.song)!;
  const sel = useEditor((s) => s.selection);
  const status = useEditor((s) => s.trackStatus);
  const lastEditMs = useEditor((s) => s.lastEditMs);
  const apply = (e: Edit | null) => editor.apply(e);
  let body: ReactNode;
  switch (sel.kind) {
    case "track":
      body = <TrackPanel song={song} id={sel.track} apply={apply} />;
      break;
    case "clips":
      body = <ClipPanel song={song} sel={sel} apply={apply} />;
      break;
    case "hits":
      body = <HitsPanel song={song} sel={sel} apply={apply} onAudition={onAudition} />;
      break;
    case "notes":
      body = <NotesPanel song={song} sel={sel} />;
      break;
    case "points":
      body = <PointsPanel song={song} sel={sel} />;
      break;
    case "range":
      body = <p className="muted">Selected range: {selectionLabel(song, sel)}. You can ask the agent something about this part.</p>;
      break;
    default:
      body = (
        <div className="insp-empty">
          <p>Select something in the arrangement to see and change its parameters.</p>
          <ul className="muted">
            <li>Click an empty drum cell: adds a hit.</li>
            <li>Click a hit: removes it (Ctrl+Z brings it back).</li>
            <li>⇧ + click or drag: select.</li>
            <li>The track name: its mix and effects.</li>
          </ul>
          <TrackLegend status={status} />
        </div>
      );
  }
  return (
    <aside className={`ed-insp card ${narrow ? "sheet" : ""}`} aria-label="Selection details">
      <div className="insp-head">
        <strong>{sel.kind === "none" ? "Details" : selectionLabel(song, sel)}</strong>
        <span className="header-spacer" />
        {narrow && (
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close details">
            <I.X />
          </button>
        )}
      </div>
      <div className="insp-body">{body}</div>
      <AskBox askRef={askRef} />
      {lastEditMs != null && <div className="insp-foot muted mono">last edit applied in {lastEditMs.toFixed(1)} ms</div>}
    </aside>
  );
}

function TrackLegend({ status }: { status: Record<string, { state: string }> }) {
  const n = Object.values(status);
  const exact = n.filter((x) => x.state === "exact").length;
  return (
    <p className="muted small-text">
      <span className="dot ok" /> exact (with effects) · <span className="dot info" /> preview · <span className="dot warn" /> preparing. {exact}/{n.length} tracks exact.
    </p>
  );
}

// ------------------------------------------------------------------ track

const FX_PARAMS: Record<string, [string, string, string, number, number, number][]> = {
  // [param, label, unit, min, max, step]
  highpass: [["cutoff_hz", "Cutoff", "Hz", 10, 22000, 10]],
  lowpass: [["cutoff_hz", "Cutoff", "Hz", 10, 22000, 10]],
  sidechain: [["depth", "Depth", "", 0, 1, 0.05], ["attack_ms", "Attack", "ms", 0, 500, 1], ["release_ms", "Release", "ms", 1, 5000, 10]],
  compressor: [["threshold_db", "Threshold", "dB", -90, 0, 1], ["ratio", "Ratio", ":1", 1, 40, 0.5], ["attack_ms", "Attack", "ms", 0, 1000, 1], ["release_ms", "Release", "ms", 1, 5000, 10], ["makeup_gain_db", "Gain", "dB", -24, 24, 0.5]],
  limiter: [["ceiling_db", "Ceiling", "dB", -30, 0, 0.1]],
  gain: [["gain_db", "Gain", "dB", -60, 24, 0.5]],
  reverb: [["room_size", "Room", "", 0, 1, 0.05], ["wet_level", "Wet", "", 0, 1, 0.05], ["dry_level", "Dry", "", 0, 1, 0.05], ["damping", "Damping", "", 0, 1, 0.05]],
  delay: [["time_beats", "Time", "beats", 0.01, 64, 0.25], ["feedback", "Feedback", "", 0, 0.99, 0.05], ["mix", "Mix", "", 0, 1, 0.05]],
  chorus: [["rate_hz", "Rate", "Hz", 0.01, 20, 0.1], ["depth", "Depth", "", 0, 1, 0.05], ["mix", "Mix", "", 0, 1, 0.05]],
  phaser: [["rate_hz", "Rate", "Hz", 0.01, 20, 0.1], ["depth", "Depth", "", 0, 1, 0.05], ["mix", "Mix", "", 0, 1, 0.05]],
  saturation: [["drive_db", "Drive", "dB", 0, 60, 0.5]],
};

const FX_NAME: Record<string, string> = {
  highpass: "High-pass filter",
  lowpass: "Low-pass filter",
  sidechain: "Sidechain",
  compressor: "Compressor",
  limiter: "Limiter",
  gain: "Gain",
  reverb: "Reverb",
  delay: "Delay",
  chorus: "Chorus",
  phaser: "Phaser",
  saturation: "Saturation",
  plugin: "Plugin",
};

const NEW_FX: Record<string, Record<string, unknown>> = {
  highpass: { type: "highpass", cutoff_hz: 150 },
  lowpass: { type: "lowpass", cutoff_hz: 8000 },
  saturation: { type: "saturation", drive_db: 6 },
  reverb: { type: "reverb", room_size: 0.4, wet_level: 0.2 },
  delay: { type: "delay", time_beats: 0.75, feedback: 0.3, mix: 0.25 },
  chorus: { type: "chorus" },
  phaser: { type: "phaser" },
  compressor: { type: "compressor", threshold_db: -18, ratio: 3 },
  gain: { type: "gain", gain_db: 0 },
};

function freeFxId(fx: FxJson[], type: string): string {
  const base = { highpass: "hp", lowpass: "lp", saturation: "sat", reverb: "verb", delay: "dly", chorus: "chorus", phaser: "phaser", compressor: "comp", gain: "gain" }[type] ?? type;
  let id = base;
  let n = 2;
  while (fx.some((f) => f.id === id)) id = `${base}${n++}`;
  return id;
}

function TrackPanel({ song, id, apply }: { song: SongJson; id: string; apply: (e: Edit | null) => void }) {
  const t = trackById(song, id);
  const [adding, setAdding] = useState("lowpass");
  if (!t) return <p className="muted">That track no longer exists.</p>;
  const fx = t.fx ?? [];
  return (
    <>
      <Section title="Mix">
        <Num label="Volume" unit="dB" value={t.gain_db ?? 0} min={-60} max={24} step={0.5} onCommit={(v) => apply(setTrackField(song, id, "gain_db", v ?? 0, `volume of ${id}`))} testid="insp-track-gain" />
        <Num label="Pan" unit="L −1 · R +1" value={t.pan ?? 0} min={-1} max={1} step={0.05} onCommit={(v) => apply(setTrackField(song, id, "pan", v ?? 0, `pan of ${id}`))} />
        <Check label="Mute (saved)" value={!!t.mute} onChange={(v) => apply(setTrackField(song, id, "mute", v, v ? `mute ${id}` : `unmute ${id}`))} />
      </Section>
      <Section title={`Effects (${fx.length})`}>
        {fx.length === 0 && <p className="muted small-text">No effects.</p>}
        {fx.map((f, i) => (
          <div className="insp-fx" key={`${f.id ?? i}-${f.type}`}>
            <div className="insp-fx-head">
              <strong>{FX_NAME[f.type] ?? f.type}</strong>
              {f.id && <span className="chip mono">{f.id}</span>}
              <span className="header-spacer" />
              <button
                type="button"
                className="btn small ghost"
                onClick={() => apply({ ops: [{ op: "remove", path: f.id ? `tracks.${id}.fx.${f.id}` : `tracks.${id}.fx[${i}]`, expect: f }], label: `remove ${FX_NAME[f.type] ?? f.type}`, track: id })}
                title="Remove this effect"
              >
                Remove
              </button>
            </div>
            {(FX_PARAMS[f.type] ?? []).map(([p, label, unit, min, max, step]) => (
              <Num key={p} label={label} unit={unit} value={f[p] as number | undefined} min={min} max={max} step={step} onCommit={(v) => v != null && apply(setFxParam(song, id, i, p, v))} />
            ))}
            {f.type === "sidechain" && <p className="muted small-text">Reacts to {String(f.key_track)}{f.key_lane ? ` · ${String(f.key_lane)}` : ""}.</p>}
            {f.type === "plugin" && <p className="muted small-text">{String(f.plugin)} (native parameters: ask the agent)</p>}
          </div>
        ))}
        <div className="insp-row">
          <select value={adding} onChange={(e) => setAdding(e.target.value)} aria-label="Effect to add">
            {Object.keys(NEW_FX).map((k) => (
              <option key={k} value={k}>
                {FX_NAME[k]}
              </option>
            ))}
          </select>
          <button type="button" className="btn small" onClick={() => apply({ ops: [{ op: "insert", path: `tracks.${id}.fx`, value: { id: freeFxId(fx, adding), ...NEW_FX[adding] } }], label: `add ${FX_NAME[adding]}`, track: id })}>
            Add effect
          </button>
        </div>
        <p className="muted small-text">In the preview, filters, gain and sidechain sound right away; the rest arrives in seconds with the track's version with effects.</p>
      </Section>
    </>
  );
}

// ------------------------------------------------------------------ clips

function ClipPanel({ song, sel, apply }: { song: SongJson; sel: Extract<Selection, { kind: "clips" }>; apply: (e: Edit | null) => void }) {
  const editor = useEditorStore();
  const t = trackById(song, sel.track);
  const first = sel.items[0];
  const clip = t?.clips?.[first?.clip ?? -1];
  if (!t || !clip) return <p className="muted">That clip no longer exists.</p>;
  const ci = first.clip;
  const chop = chopById(song, clip.chop);
  const inst = first.instance && (clip.repeat ?? 1) > 1 ? first.instance : null;
  const o = inst ? (clip.instances?.[String(inst)] ?? {}) : null;
  const setC = (field: Parameters<typeof setClip>[3], v: unknown, label: string) => apply(setClip(song, sel.track, ci, field, v, label));
  const setChop = (path: string, v: unknown, label: string) => {
    if (!chop) return;
    const full = `chops.${chop.id}.${path}`;
    const cur = path.split(".").reduce<unknown>((acc, k) => (acc as Record<string, unknown> | undefined)?.[k], chop);
    apply({ ops: [{ op: "set", path: full, value: v, expect: cur ?? null } as Op], label, track: sel.track });
  };
  return (
    <>
      {inst && o && (
        <Section title={`Only repeat ${inst}`}>
          <Check label="Muted" value={!!o.mute} onChange={(v) => apply(setPass(song, sel.track, ci, inst, { mute: v }, v ? `mute repeat ${inst}` : `unmute repeat ${inst}`))} testid="insp-pass-mute" />
          <Check label="Reversed" value={!!o.reverse} onChange={(v) => apply(setPass(song, sel.track, ci, inst, { reverse: v }, `reverse repeat ${inst}`))} testid="insp-pass-reverse" />
          <Num label="Volume" unit="dB" value={o.gain_db ?? 0} min={-60} max={24} step={0.5} onCommit={(v) => apply(setPass(song, sel.track, ci, inst, { gain_db: v ?? 0 }, `volume of repeat ${inst}`))} />
          <Num label="Pitch" unit="semitones" value={o.pitch_semitones ?? 0} min={-24} max={24} step={1} onCommit={(v) => apply(setPass(song, sel.track, ci, inst, { pitch_semitones: v ?? 0 }, `pitch of repeat ${inst}`))} />
          <p className="muted small-text">The pitch of a single repeat renders in seconds; mute, volume and reverse are instant.</p>
        </Section>
      )}
      <Section title="Clip">
        <Num label="Bar" value={clip.at_bar} min={1} max={song.meta.length_bars} step={1} onCommit={(v) => v != null && setC("at_bar", Math.round(v), "move the clip")} testid="insp-clip-bar" />
        <Num label="Offset" unit="beats" value={clip.offset_beats ?? 0} step={0.25} onCommit={(v) => setC("offset_beats", v || null, "shift the clip")} />
        <Num label="Repeats" value={clip.repeat ?? 1} min={1} max={4096} step={1} onCommit={(v) => v != null && setC("repeat", Math.round(v) === 1 ? null : Math.round(v), "change the repeats")} />
        <Num label="Length of each" unit="beats" value={clip.length_beats ?? (chop ? (chop.length_beats - (clip.trim_start_beats ?? 0)) * (clip.stretch ?? 1) : null)} min={0.0625} step={0.25} onCommit={(v) => setC("length_beats", v, "change the length")} testid="insp-clip-length" />
        <Num label="Starts inside the material" unit="beats" value={clip.trim_start_beats ?? 0} step={0.25} onCommit={(v) => setC("trim_start_beats", v || null, "trim the start")} />
        <Num label="Stretch" unit="× (pitch unchanged)" value={clip.stretch ?? 1} min={0.25} max={4} step={0.25} onCommit={(v) => setC("stretch", v === 1 ? null : v, "stretch the clip")} />
        <Num label="Volume" unit="dB" value={clip.gain_db ?? 0} min={-60} max={24} step={0.5} onCommit={(v) => setC("gain_db", v || null, "clip volume")} />
        <Check label="Reversed" value={!!clip.reverse} onChange={(v) => setC("reverse", v || null, "reverse the clip")} />
        <Num label="Fade in" unit="ms" value={clip.fade_in_ms ?? null} min={0} max={10000} step={10} onCommit={(v) => setC("fade_in_ms", v, "fade in")} />
        <Num label="Fade out" unit="ms" value={clip.fade_out_ms ?? null} min={0} max={10000} step={10} onCommit={(v) => setC("fade_out_ms", v, "fade out")} />
      </Section>
      {chop && (
        <Section title={`Chop ${chop.id} (all its clips)`} extra={<button type="button" className="btn small ghost" onClick={() => editor.openSource(chop.source)}>See in the source</button>}>
          <p className="muted small-text">
            Source {chop.source} · stem {chop.stem ?? "other"} · from bar {chop.start_downbeat} of the source
          </p>
          <Num label="Start (bar of the source)" value={chop.start_downbeat} min={1} step={1} onCommit={(v) => v != null && setChop("start_downbeat", Math.round(v), "move the chop start")} />
          <Num label="Start offset" unit="beats" value={chop.start_offset_beats ?? 0} step={0.25} onCommit={(v) => setChop("start_offset_beats", v ?? 0, "shift the chop start")} />
          <Num label="Length" unit="beats" value={chop.length_beats} min={0.25} max={128} step={1} onCommit={(v) => v != null && setChop("length_beats", v, "change the chop length")} />
          <label className="insp-field">
            <span>Warp</span>
            <select value={chop.warp?.mode ?? "resample"} onChange={(e) => setChop("warp.mode", e.target.value, "change the chop warp")} aria-label="Warp mode">
              <option value="resample">Vinyl (pitch follows tempo)</option>
              <option value="stretch">Stretch (keeps the pitch)</option>
            </select>
          </label>
          <Num label="Pitch" unit="semitones" value={chop.warp?.pitch_semitones ?? 0} min={-24} max={24} step={1} onCommit={(v) => setChop("warp.pitch_semitones", v ?? 0, "change the chop pitch")} testid="insp-chop-pitch" />
          <Num label="Crossfade between repeats" unit="ms" value={chop.fade_ms ?? 5} min={0} max={1000} step={1} onCommit={(v) => setChop("fade_ms", v ?? 5, "change the crossfade")} />
        </Section>
      )}
    </>
  );
}

// ------------------------------------------------------------------ hits

function HitsPanel({ song, sel, apply, onAudition }: { song: SongJson; sel: Extract<Selection, { kind: "hits" }>; apply: (e: Edit | null) => void; onAudition: (s: string | SoundJson, g?: number) => void }) {
  const t = trackById(song, sel.track);
  const [browse, setBrowse] = useState(false);
  const hits = useMemo(() => (t ? patternHits(song, t) : []), [song, t]);
  if (!t?.pattern) return <p className="muted">That track is no longer a drum track.</p>;
  const first = hits.find((h) => h.lane === sel.items[0].lane && Math.abs(h.beat0 - sel.items[0].beat0) < 1e-6);
  const lanes = [...new Set(sel.items.map((h) => h.lane))];
  const lane = lanes.length === 1 ? t.pattern.lanes[lanes[0]] : null;
  const vel = first?.velocity ?? 1;
  return (
    <>
      <Section title={sel.items.length === 1 ? `${laneName(sel.items[0].lane)} hit` : `${sel.items.length} hits`}>
        {sel.items.length === 1 && first && (
          <p className="muted small-text">
            {beatLabel(first.beat0)} · {first.origin === "free" ? "free hit (off the grid)" : first.origin === "override" ? "changed in this bar only" : "from the pattern (repeats)"}
          </p>
        )}
        <label className="insp-field">
          <span>Velocity</span>
          <input type="range" min={0.05} max={1} step={0.01} value={vel} onChange={(e) => apply(setHitVelocity(song, sel.track, sel.items, Number(e.target.value)))} aria-label="Hit velocity" data-testid="insp-hit-velocity" />
          <span className="mono">{Math.round(vel * 100)}%</span>
        </label>
        <p className="muted small-text">In the grid the velocity is stored as x (100%), o (60%) or 1–9 (n/9).</p>
      </Section>
      {lane && (
        <Section title={`${laneName(lanes[0])} lane (whole pattern)`}>
          <p className="mono small-text ellip" title={lane.sample ?? ""}>
            {laneSoundLabel(lane)}
          </p>
          <div className="insp-row">
            <button type="button" className="btn small" onClick={() => onAudition(hitSound(lane, lane.sample ?? null))}>
              <I.Play size={14} /> Listen
            </button>
            <button type="button" className="btn small" onClick={() => setBrowse(!browse)} data-testid="insp-change-sound" aria-expanded={browse}>
              Change sound
            </button>
          </div>
          {browse && <SoundBrowser lane={lanes[0]} current={lane.sample ?? ""} onAudition={onAudition} onPick={(ref) => {
            const path = `tracks.${sel.track}.pattern.lanes.${lanes[0]}`;
            apply({ ops: [{ op: "set", path: `${path}.sample`, value: ref, expect: lane.sample ?? null }, ...(lane.slice ? [{ op: "unset" as const, path: `${path}.slice` }] : [])], label: `change the sound of ${laneName(lanes[0])}`, track: sel.track });
            setBrowse(false);
          }} />}
          <Num label="Lane volume" unit="dB" value={lane.gain_db ?? 0} min={-60} max={24} step={0.5} onCommit={(v) => apply({ ops: [{ op: "set", path: `tracks.${sel.track}.pattern.lanes.${lanes[0]}.gain_db`, value: v ?? 0, expect: lane.gain_db ?? null }], label: `volume of ${laneName(lanes[0])}`, track: sel.track })} />
          <Num label="Lane pan" value={lane.pan ?? 0} min={-1} max={1} step={0.05} onCommit={(v) => apply({ ops: [{ op: "set", path: `tracks.${sel.track}.pattern.lanes.${lanes[0]}.pan`, value: v ?? 0, expect: lane.pan ?? null }], label: `pan of ${laneName(lanes[0])}`, track: sel.track })} />
        </Section>
      )}
    </>
  );
}

interface LibHit {
  uri: string;
  path?: string;
  type?: string;
  kit?: string;
  tags?: string[];
}

const LANE_TYPE: Record<string, string> = { kick: "kick", bd: "kick", snare: "snare", sd: "snare", clap: "clap", chat: "chat", ch: "chat", hat: "hat", hh: "chat", ohat: "ohat", oh: "ohat", ride: "cym", crash: "cym", tom: "tom", rim: "rim", perc: "perc" };

export function SoundBrowser({ lane, current, onAudition, onPick }: { lane: string; current: string; onAudition: (s: string) => void; onPick: (ref: string) => void }) {
  const store = useStore();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<LibHit[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const type = LANE_TYPE[lane] ?? LANE_TYPE[lane.split(/[-_0-9]/)[0]];
  useEffect(() => {
    let alive = true;
    const run = async () => {
      try {
        const res = await store.client.tool<{ results?: LibHit[]; hits?: LibHit[] }>("library_search", { query: q || laneName(lane), ...(type && !q ? { type } : {}), limit: 30, similar_to: q ? undefined : current });
        if (alive) setResults(res.results ?? res.hits ?? []);
      } catch (e) {
        try {
          const res = await store.client.tool<{ results?: LibHit[]; hits?: LibHit[] }>("library_search", { query: q || laneName(lane), limit: 30 });
          if (alive) setResults(res.results ?? res.hits ?? []);
        } catch {
          if (alive) setErr(e instanceof Error ? e.message : String(e));
        }
      }
    };
    const id = setTimeout(run, 250);
    return () => {
      alive = false;
      clearTimeout(id);
    };
  }, [q, lane, type, current, store]);
  return (
    <div className="sound-browser" data-testid="sound-browser">
      <input type="search" placeholder="Search the library (e.g. punchy, 909, dry)" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search sounds" />
      {err && <p className="muted small-text">Could not search the library: {err}</p>}
      {results === null && !err && <p className="muted small-text">Searching…</p>}
      {results && results.length === 0 && <p className="muted small-text">Nothing similar. Try another word.</p>}
      <ul>
        {(results ?? []).map((r) => (
          <li key={r.uri} className={r.uri === current ? "current" : ""}>
            <button type="button" className="icon-btn" onClick={() => onAudition(r.uri)} aria-label={`Listen to ${r.uri}`} title="Listen">
              <I.Play size={13} />
            </button>
            <span className="ellip" title={r.uri}>
              {(r.path ?? r.uri).split("/").pop()}
              {r.kit && <span className="muted"> · {r.kit}</span>}
            </span>
            <button type="button" className="btn small" onClick={() => onPick(r.uri)} disabled={r.uri === current} data-testid="sound-use">
              Use
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ------------------------------------------------------------------ notes / points

function NotesPanel({ song, sel }: { song: SongJson; sel: Extract<Selection, { kind: "notes" }> }) {
  const editor = useEditorStore();
  const t = trackById(song, sel.track);
  const notes = t ? trackNotes(song, t) : [];
  const n = notes.find((x) => x.beat === sel.items[0]?.beat && x.pitch === sel.items[0]?.pitch);
  if (!t || !n) return <p className="muted">That note no longer exists.</p>;
  const update = (d: Parameters<typeof changeNotes>[3]) => {
    const e = changeNotes(song, sel.track, sel.items, d);
    if (e && editor.apply(e)) editor.select({ ...sel, items: sel.items.map((x) => ({ ...x, beat: x.beat + (d.beats ?? 0), pitch: x.pitch + (d.pitch ?? 0) })) });
  };
  return (
    <Section title={sel.items.length === 1 ? `Note ${noteName(n.pitch)}` : `${sel.items.length} notes`}>
      {n.phrase && <p className="warn-text small-text">It belongs to the phrase “{n.phrase}”: the change applies to all its repeats.</p>}
      <Num label="Pitch" unit={noteName(n.pitch)} value={n.pitch} min={0} max={127} step={1} onCommit={(v) => v != null && update({ pitch: Math.round(v) - n.pitch })} testid="insp-note-pitch" />
      <Num label="Starts" unit={`beat (bar ${Math.floor((n.beat - 1) / BEATS_PER_BAR) + 1})`} value={n.beat} min={1} step={0.25} onCommit={(v) => v != null && update({ beats: v - n.beat })} />
      <Num label="Length" unit="beats" value={n.length} min={0.0625} step={0.25} onCommit={(v) => v != null && update({ length: v - n.length })} />
      <Num label="Velocity" unit="1–127" value={n.velocity} min={1} max={127} step={1} onCommit={(v) => v != null && update({ velocity: v })} />
      <p className="muted small-text">Changing notes re-renders the instrument (seconds); meanwhile the previous version plays.</p>
    </Section>
  );
}

function PointsPanel({ song, sel }: { song: SongJson; sel: Extract<Selection, { kind: "points" }> }) {
  const editor = useEditorStore();
  const a = song.automation?.find((x) => x.target === sel.target);
  const i = sel.items[0];
  const p = a?.points[i];
  if (!a || !p) return <p className="muted">That point no longer exists.</p>;
  const unit = sel.target.endsWith("_hz") ? "Hz" : sel.target.endsWith("_db") ? "dB" : "";
  const set = (bar: number, value: number) => editor.apply({ ops: [{ op: "set", path: `automation.${sel.target}.points[${i}]`, value: [round6(bar), round6(value)], expect: p }], label: "adjust an automation point" });
  return (
    <Section title={`Automation · ${sel.target.split(".").slice(2).join(".")}`}>
      <Num label="Bar" value={p[0]} min={1} max={song.meta.length_bars + 1} step={0.25} onCommit={(v) => v != null && set(v, p[1])} />
      <Num label="Value" unit={unit} value={p[1]} step={unit === "Hz" ? 50 : 0.1} onCommit={(v) => v != null && set(p[0], v)} />
      <label className="insp-field">
        <span>Curve</span>
        <select value={a.curve ?? "lin"} onChange={(e) => editor.apply({ ops: [{ op: "set", path: `automation.${sel.target}.curve`, value: e.target.value, expect: a.curve ?? null }], label: "change the curve" })}>
          <option value="lin">Linear</option>
          <option value="exp">Exponential</option>
          <option value="step">Steps</option>
        </select>
      </label>
    </Section>
  );
}

// ------------------------------------------------------------------ ask

function AskBox({ askRef }: { askRef: RefObject<HTMLTextAreaElement | null> }) {
  const editor = useEditorStore();
  const song = useEditor((s) => s.song)!;
  const sel = useEditor((s) => s.selection);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const pending = useApp((s) => s.feedback).filter((e) => e.type === "comment" && e.selection).length;
  const disabled = sel.kind === "none";
  const send = async () => {
    if (!text.trim() || disabled) return;
    setSending(true);
    const ok = await editor.ask(text);
    setSending(false);
    if (ok) setText("");
  };
  return (
    <div className="ask-box">
      <label htmlFor="ed-ask">
        <strong>Ask the agent</strong>
        <span className="muted"> {disabled ? "· select something first" : `· about: ${selectionLabel(song, sel)}`}</span>
      </label>
      <textarea
        id="ed-ask"
        ref={askRef}
        rows={2}
        placeholder={disabled ? "Select a hit, a clip, notes or a range…" : "e.g. remove this · make this sound more filtered · repeat this cut but reversed"}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            void send();
          }
          if (e.key === "Escape") (e.target as HTMLTextAreaElement).blur();
        }}
        disabled={disabled}
        data-testid="ed-ask"
      />
      <div className="insp-row">
        <span className="muted small-text">{pending ? `${pending} request${pending === 1 ? "" : "s"} with a selection in the feedback` : "It goes to the feedback, pointing exactly at this."}</span>
        <span className="header-spacer" />
        <button type="button" className="btn small primary" onClick={() => void send()} disabled={disabled || !text.trim() || sending} data-testid="ed-ask-send">
          {sending ? "Sending…" : "Send"}
        </button>
      </div>
    </div>
  );
}


