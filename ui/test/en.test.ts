// English copy + number formatting (WP14 finding 5).
import { describe, expect, it } from "vitest";
import {
  alarmCopy,
  describeChopScore,
  fmtBpm,
  fmtDb,
  fmtMs,
  fmtNum,
  fmtPct,
  humanizeJustification,
  friendlyError,
  keyLabel,
  parseKey,
  sameTonic,
  scoreVerdict,
  spellTonic,
} from "../src/text/en";

describe("number formatting", () => {
  it("never prints floating point noise", () => {
    expect(fmtBpm(249.99999999999793)).toBe("250");
    expect(fmtBpm(260.8)).toBe("260.8");
    expect(fmtBpm(120.04999)).toBe("120");
    expect(fmtNum(-0.0001, 1)).toBe("0");
    expect(fmtNum(Number.NaN)).toBe("—");
    expect(fmtNum(null)).toBe("—");
  });
  it("dB, %, ms with units", () => {
    expect(fmtDb(-13.2345)).toBe("-13.2 dB");
    expect(fmtDb(3, { sign: true })).toBe("+3 dB");
    expect(fmtDb(0, { sign: true })).toBe("0 dB");
    expect(fmtPct(0.8749)).toBe("87%");
    expect(fmtPct(0.0001)).toBe("<1%");
    expect(fmtPct(0)).toBe("0%");
    expect(fmtMs(3.14159)).toBe("3.1 ms");
    expect(fmtMs(37.6)).toBe("38 ms");
  });
});

describe("keys: enharmonic spellings are the same note", () => {
  it("D# = Eb, and one spelling is shown (the song's)", () => {
    expect(sameTonic("D#", "Eb")).toBe(true);
    expect(sameTonic("F#", "Gb")).toBe(true);
    expect(sameTonic("C", "D")).toBe(false);
    expect(spellTonic("D#", "Eb")).toBe("Eb");
    expect(spellTonic("Eb", "D#")).toBe("D#");
    expect(spellTonic("A#", "F")).toBe("A#"); // F is neutral → sharps
    expect(keyLabel("D#", "major", "Eb")).toBe("Eb major");
    expect(keyLabel("F#", "minor", "F#m")).toBe("F# minor");
  });
  it("parses modes", () => {
    expect(parseKey("F#m")).toMatchObject({ pc: 6, mode: "minor" });
    expect(parseKey("Bb minor")).toMatchObject({ pc: 10, mode: "minor", accidental: "b" });
    expect(parseKey("C major")).toMatchObject({ pc: 0, mode: "major" });
    expect(parseKey("Eb")).toMatchObject({ pc: 3, mode: null });
    expect(parseKey("")).toBeNull();
  });
});

// Every code ears can emit (src/muestra/ears/*.py, docs/ears.md).
const EARS_CODES = [
  "mix_silent", "clipping", "true_peak_hot", "loudness_off_target", "over_compressed", "no_loudness_target",
  "no_sidechain", "low_end_collision", "sidechain_missing", "sidechain_weak", "sidechain_no_recovery",
  "dc_offset", "low_end_phase", "track_silent", "track_inaudible",
  "click", "loop_seam_click",
  "lane_offset", "notes_offset", "swing_mismatch", "grid_drift", "clip_offset", "grid_offset",
  "track_transposed", "key_mismatch", "sample_detuned", "bass_sample_clash",
  ...["sub", "bass", "low_mid", "mid", "high_mid", "presence", "air"].flatMap((b) => [`spectral_${b}_excess`, `spectral_${b}_deficit`]),
];

describe("alarm copy", () => {
  it.each(EARS_CODES)("%s has a plain title and a one-line explanation", (code) => {
    const c = alarmCopy(code);
    expect(c.title.length).toBeGreaterThan(3);
    expect(c.explain.length).toBeGreaterThan(20);
    expect(c.explain).not.toContain("\n");
    // never the raw code, never underscores / the code's own jargon
    expect(c.title).not.toMatch(/_/);
    expect(c.title.toLowerCase()).not.toBe(code.replace(/_/g, " "));
    expect(c.title).not.toMatch(/\b(deficit|excess|target|loudness)\b/i);
  });
  it("spectral codes name the band in plain words", () => {
    expect(alarmCopy("spectral_sub_deficit").title).toBe("Not enough sub bass");
    expect(alarmCopy("spectral_presence_excess").title).toBe("Too much presence");
    expect(alarmCopy("spectral_air_deficit").title).toBe("Not enough air");
    expect(alarmCopy("spectral_sub_deficit").explain).toContain("20–60 Hz");
    expect(alarmCopy("loudness_off_target").title).toBe("Volume far from the goal");
  });
  it("unknown codes fall back gracefully, never to the raw code", () => {
    const c = alarmCopy("some_future_check");
    expect(c.title).toBe("Notice from the agent's ears");
    expect(c.explain.length).toBeGreaterThan(20);
    expect(alarmCopy("spectral_weird_excess").title).toContain("Too much");
  });
});

describe("chop score in musician words", () => {
  const reasons = [
    "Loop continuity: 0.912 (spectrum and level at the loop point).",
    "Steady pulse: 0.950; residual irregularity 0.52% after discounting the gradual tempo drift.",
    "Relative energy: 0.870; onsets per second: 3.25.",
    "Tonal content: 0.350; overlap with the vocal (possible bleed): 0.180.",
    "Preview without warp: render_chop is not implemented yet; original excerpt with 5 ms fades.",
  ];
  const { facets, rest } = describeChopScore(reasons);
  it("answers the questions a musician asks", () => {
    const by = Object.fromEntries(facets.map((f) => [f.key, f]));
    expect(by.seam.label).toBe("How well the loop closes");
    expect(by.seam.verdict).toBe("closes very well");
    expect(by.pulse.label).toBe("Tempo stability");
    expect(by.motion.label).toBe("How much movement it has");
    expect(by.motion.extra).toContain("3.3 hits per second");
    expect(by.bleed.verdict).toBe("a little vocal bleeds through");
  });
  it("no jargon survives and unknown lines are kept as notes", () => {
    const text = facets.map((f) => `${f.label} ${f.verdict} ${f.extra ?? ""}`).join(" ");
    expect(text).not.toMatch(/residual irregularity|continuity|drift|0\.\d{3}/i);
    expect(rest).toHaveLength(1);
    expect(scoreVerdict(0.82)).toBe("very good candidate");
    expect(scoreVerdict(0.1)).toBe("weak");
  });
  it("still reads the Spanish sentences older projects have on disk", () => {
    const old = describeChopScore([
      "Continuidad del loop: 0.912 (espectro y nivel en el punto de vuelta).",
      "Pulso estable: 0.950; irregularidad residual 0.52% descontando la deriva gradual del tempo.",
      "Energía relativa: 0.870; ataques por segundo: 3.25.",
      "Contenido tonal: 0.350; coincidencia con voz (posible filtración): 0.180.",
    ]);
    expect(old.facets.map((f) => f.key)).toEqual(["seam", "pulse", "motion", "tonal", "bleed"]);
    expect(old.facets).toEqual(facets);
    expect(old.rest).toHaveLength(0);
  });
});

describe("friendlyError", () => {
  it("maps backend issue codes to plain words and keeps the backend text as detail", () => {
    const e = Object.assign(new Error("Clip ends at beat 128 but the song ends at beat 64"), {
      status: 422,
      issues: [{ code: "clip_overrun", message: "Clip ends at beat 128 but the song ends at beat 64", path: "x" }],
    });
    const f = friendlyError(e);
    expect(f.message).toMatch(/is longer/);
    expect(f.message).not.toContain("Clip ends");
    expect(f.detail).toContain("Clip ends at beat 128");
    expect(f.code).toBe("clip_overrun");
  });
  it("network failure", () => {
    const f = friendlyError(Object.assign(new Error("chops_choose: no connection to the API (TypeError)"), { status: null, issues: [] }));
    expect(f.code).toBe("network");
    expect(f.advice).toContain("muestra serve");
  });
  it("error without an issue: generic message, raw text as detail", () => {
    const f = friendlyError(Object.assign(new Error("boom happened"), { status: 500, issues: [] }), "Could not do it");
    expect(f.message).toBe("Could not do it.");
    expect(f.detail).toBe("boom happened");
    expect(f.advice).toBeNull();
  });
  it("an issue with an unknown code: the backend message is shown as is, its hint as advice", () => {
    const f = friendlyError(Object.assign(new Error("x"), { status: 422, issues: [{ code: "other", message: "The candidate is already in use", hint: "Pick another one" }] }));
    expect(f.message).toBe("The candidate is already in use");
    expect(f.advice).toBe("Pick another one");
    expect(f.detail).toBeNull();
    expect(f.code).toBe("other");
  });
});

describe("humanizeJustification", () => {
  it("drops the raw score sentences, keeps the agent's words", () => {
    const raw = "I pick this 4-bar loop because it closes well. Starts at 15.28 s; local tempo 246.2 BPM. Loop continuity: 0.718 (spectrum and level at the loop point). Steady pulse: 0.730; residual irregularity 3.14% after discounting the drift. Relative energy: 0.925; onsets per second: 8.21. Tonal content: 0.421; overlap with the vocal (possible bleed): 0.007.";
    const h = humanizeJustification(raw);
    expect(h).toContain("I pick this 4-bar loop because it closes well.");
    expect(h).toContain("246.2 BPM");
    expect(h).not.toMatch(/irregularity|continuity|Steady pulse|Tonal content/i);
  });
  it("also drops the Spanish score sentences of older projects", () => {
    const raw = "Elijo este loop de 4 compases porque cierra bien. Continuidad del loop: 0.718 (espectro). Pulso estable: 0.730; irregularidad residual 3.14%.";
    expect(humanizeJustification(raw)).toBe("Elijo este loop de 4 compases porque cierra bien.");
  });
});
