// English copy and number formatting, in one place.
//
// * Number rules (WP14 finding 5): every number the UI prints goes through
//   one of the fmt* helpers, with a sensible precision and a unit
//   (decimal point).
// * Alarm copy: a plain title + a one-line plain explanation for every
//   code ears can emit (docs/ears.md; src/muestra/ears/*.py), with graceful
//   fallbacks for codes that do not exist yet.
// * Error copy: known backend issue codes → plain words; the raw backend
//   string is only ever kept as a secondary detail.

// ---------------------------------------------------------------- numbers

/** Round to `max` decimals and drop trailing zeros. Non-finite → "—". */
export function fmtNum(n: number | null | undefined, max = 1): string {
  if (n == null || !Number.isFinite(n)) return "—";
  const r = Number(n.toFixed(max));
  return Object.is(r, -0) ? "0" : String(r);
}

/** 249.99999999999793 → "250", 260.8 → "260.8". */
export function fmtBpm(n: number | null | undefined): string {
  return fmtNum(n, 1);
}

export function fmtDb(n: number | null | undefined, opts: { sign?: boolean; unit?: boolean } = {}): string {
  if (n == null || !Number.isFinite(n)) return "—";
  const s = fmtNum(n, 1);
  const signed = opts.sign && n > 0.05 ? `+${s}` : s;
  return opts.unit === false ? signed : `${signed} dB`;
}

export function fmtLufs(n: number | null | undefined): string {
  return n == null || !Number.isFinite(n) ? "—" : `${fmtNum(n, 1)} LUFS`;
}

/** 0..1 → "87%"; tiny non-zero values read "<1%" instead of "0%". */
export function fmtPct(frac: number | null | undefined, digits = 0): string {
  if (frac == null || !Number.isFinite(frac)) return "—";
  const p = frac * 100;
  if (p > 0 && p < 0.5 && digits === 0) return "<1%";
  return `${fmtNum(p, digits)}%`;
}

export function fmtMs(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return "—";
  return `${fmtNum(n, Math.abs(n) < 10 ? 1 : 0)} ms`;
}

export function fmtBeats(n: number): string {
  return `${fmtNum(n, 2)} ${Math.abs(n - 1) < 1e-9 ? "beat" : "beats"}`;
}

export function signed(n: number, digits = 0): string {
  const s = fmtNum(n, digits);
  return n > 0 && s !== "0" ? `+${s}` : s;
}

// ---------------------------------------------------------------- keys

const PC: Record<string, number> = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];

export interface ParsedKey {
  /** pitch class 0..11 */
  pc: number;
  /** the spelling used by the input ("D#", "Eb") */
  accidental: "#" | "b" | "";
  mode: "major" | "minor" | null;
}

/** "Eb", "D#", "F#m", "Bb minor", "C major" → pitch class + mode. */
export function parseKey(raw: string | null | undefined): ParsedKey | null {
  if (!raw) return null;
  const m = /^\s*([A-Ga-g])\s*([#♯b♭]?)\s*(.*)$/.exec(raw);
  if (!m) return null;
  const base = PC[m[1].toUpperCase()];
  const acc = m[2] === "#" || m[2] === "♯" ? "#" : m[2] === "b" || m[2] === "♭" ? "b" : "";
  const pc = (base + (acc === "#" ? 1 : acc === "b" ? -1 : 0) + 12) % 12;
  const rest = m[3].trim().toLowerCase();
  const mode = /^(m|min|minor|menor)\b/.test(rest) && !/^maj/.test(rest) ? "minor" : /^(maj|major|mayor)/.test(rest) ? "major" : null;
  return { pc, accidental: acc, mode };
}

/** Same note, whatever the spelling: D# = Eb. */
export function sameTonic(a: string | null | undefined, b: string | null | undefined): boolean {
  const x = parseKey(a);
  const y = parseKey(b);
  return !!x && !!y && x.pc === y.pc;
}

/** One spelling for both: use the song's (target) accidental where the
 *  pitch class allows both, sharps otherwise. */
export function spellTonic(tonic: string, like: string | null | undefined): string {
  const k = parseKey(tonic);
  if (!k) return tonic;
  const pref = parseKey(like)?.accidental === "b" ? FLAT_NAMES : SHARP_NAMES;
  return pref[k.pc];
}

export function keyLabel(tonic: string, mode: "major" | "minor" | null | undefined, like?: string | null): string {
  const name = spellTonic(tonic, like ?? tonic);
  return mode === "minor" ? `${name} minor` : mode === "major" ? `${name} major` : name;
}

// ---------------------------------------------------------------- alarms

export interface AlarmCopy {
  title: string;
  /** one plain sentence: what it means for the music */
  explain: string;
}

/** name, range and how to say "too much / too little" of it */
const BAND_EN: Record<string, { name: string; hz: string; more: string; less: string }> = {
  sub: { name: "sub bass", hz: "20–60 Hz", more: "Too much sub bass", less: "Not enough sub bass" },
  bass: { name: "bass", hz: "60–250 Hz", more: "Too much bass", less: "Not enough bass" },
  low_mid: { name: "low mids", hz: "250–500 Hz", more: "Too much low mids", less: "Not enough low mids" },
  mid: { name: "mids", hz: "500 Hz–2 kHz", more: "Too much mids", less: "Not enough mids" },
  high_mid: { name: "high mids", hz: "2–4 kHz", more: "Too much high mids", less: "Not enough high mids" },
  presence: { name: "presence", hz: "4–8 kHz", more: "Too much presence", less: "Not enough presence" },
  air: { name: "air", hz: "8–20 kHz", more: "Too much air", less: "Not enough air" },
};

const ALARMS: Record<string, AlarmCopy> = {
  // loudness / technical
  mix_silent: { title: "The mix is silent", explain: "There is nothing to hear: check mutes, gains and that the clips fall inside the rendered range." },
  clipping: { title: "Digital clipping", explain: "The audio went over the ceiling and gets cut off: it sounds harsh. Turn the level or the master limiter down." },
  true_peak_hot: { title: "True peak too high", explain: "It is right up against the ceiling: as an MP3 or on a phone it may distort. Leave it some headroom." },
  loudness_off_target: { title: "Volume far from the goal", explain: "It sounds louder or quieter than what you asked for in the master (LUFS). Compare with your reference." },
  over_compressed: { title: "Too compressed", explain: "There is hardly any difference left between loud and soft hits: it feels flat and has no punch." },
  no_loudness_target: { title: "No volume goal", explain: "The master has no volume goal (LUFS): the final level is left to guesswork." },
  dc_offset: { title: "Constant (DC) offset", explain: "The signal has a constant shift that eats headroom and can cause clicks. A high-pass filter fixes it." },
  low_end_phase: { title: "Low end out of phase", explain: "The left and right low end cancel each other out: in mono or on small speakers it disappears." },
  track_silent: { title: "Silent track", explain: "This track makes no sound: check that it is not muted or out of range." },
  track_inaudible: { title: "Track almost inaudible", explain: "It is so quiet in the mix that you cannot hear it. Turn it up or take it out." },
  // low end
  low_end_collision: { title: "Low end clashing", explain: "The bass and the kick play together in the low end and mask each other." },
  no_sidechain: { title: "Kick and bass without sidechain", explain: "The bass and the kick do not make room for each other; with a sidechain the kick hits cleaner." },
  sidechain_missing: { title: "The sidechain is missing", explain: "The low end clashes and there is no sidechain compression to sort it out." },
  sidechain_weak: { title: "Sidechain too gentle", explain: "The effect pumps so little that you barely notice it: the kick is still masked." },
  sidechain_no_recovery: { title: "The sidechain does not recover", explain: "The volume ducks with every hit but takes too long to come back: the bass feels dull." },
  // clicks
  click: { title: "Clicks at the cuts", explain: "You can hear a “tick” at the edge of a cut or a note; a short fade usually fixes it." },
  loop_seam_click: { title: "Click when the loop repeats", explain: "The end of the loop does not join up with the start and you hear a jump when it comes around." },
  // timing
  lane_offset: { title: "Lane off the grid", explain: "One drum hit lands consistently before or after the beat." },
  notes_offset: { title: "Notes off the grid", explain: "The notes on this track start before or after the beat." },
  swing_mismatch: { title: "The swing does not match", explain: "The “swing” of this track is different from the rest, and rhythmically they do not fit together." },
  grid_drift: { title: "The tempo drifts", explain: "The sample gradually slips away from the grid over the loop." },
  clip_offset: { title: "Cut out of time", explain: "One cut of the sample starts shifted from the beat." },
  grid_offset: { title: "The whole sample is shifted", explain: "The entire sample lands a little before or after the grid." },
  // tonal
  key_mismatch: { title: "Out of key", explain: "What plays is not in the key of the song: it may sound “out of tune” against the rest." },
  track_transposed: { title: "Transposed track", explain: "This track is pitched up or down relative to the rest." },
  sample_detuned: { title: "Sample out of tune", explain: "The sample ended up slightly out of tune against the rest and will “beat”." },
  bass_sample_clash: { title: "The bass clashes with the sample", explain: "The notes of the bass and those of the sample do not harmonize." },
  bass_chord_clash: { title: "Wrong bass notes for the chord", explain: "In some bars the bass plays a note that rubs against the chord the sample is playing." },
  bass_pitch_off: { title: "The bass sounds at another pitch", explain: "The bass instrument sounds higher or lower than the notes written for it." },
  bass_detuned: { title: "Bass out of tune", explain: "The bass instrument sits between two notes and will “beat” against the rest." },
  // spectral extras not generated by ears but produced by older mocks/versions
  low_end_masking: { title: "Low end clashing", explain: "Two tracks compete for the same low end and mask each other." },
  masking: { title: "Low end clashing", explain: "Two tracks compete for the same low end and mask each other." },
  true_peak: { title: "True peak too high", explain: "It is right up against the ceiling: as an MP3 or on a phone it may distort." },
  alignment: { title: "Off the grid", explain: "The hits land shifted from the beat." },
  off_grid: { title: "Off the grid", explain: "The hits land shifted from the beat." },
  clicks: { title: "Clicks at the cuts", explain: "You can hear a “tick” at the edge of a cut; a short fade usually fixes it." },
  out_of_key: { title: "Out of key", explain: "What plays is not in the key of the song." },
  tonal: { title: "Out of key", explain: "What plays is not in the key of the song." },
  key: { title: "Out of key", explain: "What plays is not in the key of the song." },
  loudness: { title: "Overall volume", explain: "The overall volume is away from what is expected." },
  too_quiet: { title: "Too quiet", explain: "It sounds quieter than usual for this style." },
  too_loud: { title: "Too loud", explain: "It sounds louder than usual and leaves little headroom." },
};

/** Title + plain explanation for any alarm code, graceful for unknown ones. */
export function alarmCopy(code: string): AlarmCopy {
  const known = ALARMS[code];
  if (known) return known;
  const sp = /^spectral_([a-z_]+)_(excess|deficit)$/.exec(code);
  if (sp) {
    const band = BAND_EN[sp[1]];
    const name = band ? `the ${band.name} (${band.hz})` : `the “${sp[1].replace(/_/g, " ")}” band`;
    return sp[2] === "excess"
      ? { title: band ? band.more : "Too much in one frequency band", explain: `There is too much in ${name} compared with your reference: the mix may sound heavy or muddy there.` }
      : { title: band ? band.less : "Not enough in one frequency band", explain: `There is too little in ${name} compared with your reference: the mix may sound thin or dull there.` };
  }
  return { title: "Notice from the agent's ears", explain: "The automatic analysis flagged something this version of the app cannot explain yet; the message below has the detail." };
}

export function severityLabel(s: "info" | "warn" | "error"): string {
  return s === "error" ? "serious" : s === "warn" ? "warning" : "note";
}

// ---------------------------------------------------------------- chop scores

export interface ScoreFacet {
  key: "seam" | "pulse" | "motion" | "tonal" | "bleed";
  /** question a musician asks */
  label: string;
  /** the answer in words */
  verdict: string;
  /** 0..1 for the little bar, when there is one */
  level: number | null;
  /** extra number in plain terms, if any */
  extra?: string;
}

function band(v: number, cuts: [number, string][], last: string): string {
  for (const [c, w] of cuts) if (v >= c) return w;
  return last;
}

// The backend writes its four score sentences as text ("<label>: <number>;
// <second label>: <number>."). Only the leading label of each sentence is
// matched, in English and in the Spanish older projects have on disk; the
// second label is free text.
const NUM = "(\\d+(?:\\.\\d+)?)";
const SEAM_LABEL = "(?:Loop continuity|Loop seam|Seam continuity|Continuidad del loop)";
const PULSE_LABEL = "(?:Steady pulse|Stable pulse|Pulse stability|Pulso estable)";
const ENERGY_LABEL = "(?:Relative energy|Energ[ií]a relativa)";
const TONAL_LABEL = "(?:Tonal content|Contenido tonal)";
const SEAM_RE = new RegExp(`${SEAM_LABEL}:\\s*${NUM}`, "i");
const PULSE_RE = new RegExp(`${PULSE_LABEL}:\\s*${NUM}`, "i");
const MOTION_RE = new RegExp(`${ENERGY_LABEL}:\\s*${NUM};?\\s*[^:;]*:\\s*${NUM}`, "i");
const TONAL_RE = new RegExp(`${TONAL_LABEL}:\\s*${NUM};?\\s*[^:;]*:\\s*${NUM}`, "i");
const SCORE_SENTENCE_RE = new RegExp(`^(?:${SEAM_LABEL}|${PULSE_LABEL}|${ENERGY_LABEL}|${TONAL_LABEL})\\s*:`, "i");

/** The backend's four score sentences → what a musician wants to know. Lines
 *  it cannot parse come back in `rest` (kept as plain notes). */
export function describeChopScore(reasons: readonly string[] | null | undefined): { facets: ScoreFacet[]; rest: string[] } {
  const facets: ScoreFacet[] = [];
  const rest: string[] = [];
  for (const r of reasons ?? []) {
    let m: RegExpExecArray | null;
    if ((m = SEAM_RE.exec(r))) {
      const v = Number(m[1]);
      facets.push({
        key: "seam",
        label: "How well the loop closes",
        verdict: band(v, [[0.8, "closes very well"], [0.55, "closes well"], [0.3, "you can hear the jump when it repeats"]], "the jump is quite noticeable"),
        level: v,
      });
    } else if ((m = PULSE_RE.exec(r))) {
      const v = Number(m[1]);
      facets.push({
        key: "pulse",
        label: "Tempo stability",
        verdict: band(v, [[0.8, "steady, the pulse barely moves"], [0.5, "somewhat uneven"]], "the tempo moves quite a bit"),
        level: v,
      });
    } else if ((m = MOTION_RE.exec(r))) {
      const e = Number(m[1]);
      const hits = Number(m[2]);
      facets.push({
        key: "motion",
        label: "How much movement it has",
        verdict: band(hits, [[4, "very busy"], [2, "busy"], [0.8, "calm"]], "almost no hits"),
        level: Math.min(1, hits / 4),
        extra: `${fmtNum(hits, 1)} hits per second · ${band(e, [[0.8, "loud"], [0.4, "medium volume"]], "soft")} for this source`,
      });
    } else if ((m = TONAL_RE.exec(r))) {
      const t = Number(m[1]);
      const bleed = Number(m[2]);
      facets.push({
        key: "tonal",
        label: "How melodic it is",
        verdict: band(t, [[0.6, "very melodic"], [0.3, "somewhat melodic"]], "mostly percussive or noisy"),
        level: t,
      });
      if (bleed >= 0.15) {
        facets.push({
          key: "bleed",
          label: "Vocal bleed",
          verdict: bleed >= 0.4 ? "quite a lot of vocal in the background" : "a little vocal bleeds through",
          level: Math.min(1, bleed),
        });
      }
    } else {
      rest.push(r);
    }
  }
  return { facets, rest };
}

/** Overall verdict for the 0..1 score (the card's headline). */
export function scoreVerdict(v: number): string {
  return band(v, [[0.75, "very good candidate"], [0.5, "good candidate"], [0.3, "doubtful"]], "weak");
}

// ---------------------------------------------------------------- errors

export interface ApiIssueLike {
  code?: string;
  message?: string;
  hint?: string | null;
  path?: string;
}

export interface FriendlyError {
  /** plain words, what to tell the person */
  message: string;
  /** what to do about it, when we know */
  advice: string | null;
  /** the backend's own text, secondary */
  detail: string | null;
  code: string | null;
}

const ISSUE_COPY: Record<string, { message: string; advice?: string }> = {
  clip_overrun: {
    message: "That cut is longer and the clip no longer fits in the song.",
    advice: "Make the song longer (length_bars) or lower the clip's repeats; ask the agent.",
  },
  clip_position: { message: "The clip would start before the beginning of the song.", advice: "Ask the agent to move it." },
  chop_overrun: { message: "The adjusted cut does not fit in the source's beat grid.", advice: "Try a smaller adjustment." },
  stale_candidates: {
    message: "Those candidates are out of date: the source or its grid changed since the agent proposed them.",
    advice: "Ask the agent to look for candidates again.",
  },
  ref_not_found: { message: "I could not find that candidate or that source.", advice: "The agent may have regenerated them; reload the list." },
  grid_mismatch: { message: "The cut does not match the beat grid.", advice: "Try another candidate or no adjustment." },
  invalid_value: { message: "One of the values is not valid.", advice: "Check the chop name and the adjustment." },
  out_of_range: { message: "A value is out of range.", advice: "Try a smaller adjustment." },
  duplicate_id: { message: "Something with that name already exists." },
  file_not_found: { message: "A file is missing from the project.", advice: "Ask the agent to regenerate it." },
  invalid_audio: { message: "That audio could not be read." },
  project_locked: { message: "This screen is tied to another project.", advice: "Run `muestra serve` with the project you want." },
  not_implemented: { message: "That feature is not available on the server yet." },
  internal_error: { message: "Something failed inside the server.", advice: "Look at the terminal where `muestra serve` is running." },
  cancelled: { message: "It was cancelled before it started." },
  too_large: { message: "The request is too large." },
  already_exists: { message: "That already exists." },
};

/** Map any thrown error (ApiError with issues, network failure, …) to plain
 *  copy. Known issue codes get their own copy (backend text as `detail`);
 *  any other issue shows the backend's message and hint as they are. */
export function friendlyError(
  e: unknown,
  what = "The action could not be completed",
): FriendlyError {
  const err = e as { message?: string; status?: number | null; issues?: ApiIssueLike[] } | null;
  const issues = Array.isArray(err?.issues) ? err!.issues! : [];
  const raw = err?.message ?? (typeof e === "string" ? e : null);
  const first = issues.find((i) => i.code && ISSUE_COPY[i.code]) ?? null;
  if (first?.code) {
    const c = ISSUE_COPY[first.code];
    return { message: c.message, advice: c.advice ?? null, detail: first.message ?? raw, code: first.code };
  }
  if (err && err.status == null && raw) {
    return {
      message: "I could not reach the server.",
      advice: "Check that `muestra serve` is still running and that you can reach the computer.",
      detail: raw,
      code: "network",
    };
  }
  if (err?.status === 401 || err?.status === 403) {
    return { message: "The server did not let me in.", advice: "Open the link `muestra serve` shows in the terminal.", detail: raw, code: "unauthorized" };
  }
  const code = issues[0]?.code ?? null;
  // an issue the backend wrote for people (same language as this UI) is
  // shown as is, with its hint; a bare transport/HTTP error stays a detail
  const own = issues[0]?.message?.trim();
  if (own) return { message: own, advice: issues[0]?.hint ?? null, detail: null, code };
  return { message: what + ".", advice: null, detail: raw ?? null, code };
}

// ---------------------------------------------------------------- versions without audio

/** What to say to the agent to get the audio of a version back. */
export function regenRequest(version: string): string {
  return `Version ${version} has no audio (renders/ was deleted). Regenerate it by rendering ${version}, without changing the song.`;
}

/** The agent's pick justification embeds the raw score sentences ("Steady
 *  pulse: 0.730; residual irregularity 3.14%…"). Keep the human sentences,
 *  drop the ones the facets already say in musician words. */
export function humanizeJustification(text: string): string {
  const sentences = text.split(/(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡])/);
  const kept = sentences.filter((s) => !SCORE_SENTENCE_RE.test(s.trim()));
  return (kept.length ? kept : sentences).join(" ").trim();
}
