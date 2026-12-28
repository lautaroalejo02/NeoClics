// Short labels for lane sounds (WP17 slice lanes).

import type { LaneJson } from "./song";

/** "kick-01" or "slice of chop c1 (beat 3, 1 b)" (WP17 slice lanes). */
export function laneSoundLabel(lane: Pick<LaneJson, "sample" | "slice" | "pitch_semitones" | "reverse" | "choke">): string {
  const tune = (lane.pitch_semitones ? ` · ${lane.pitch_semitones > 0 ? "+" : ""}${lane.pitch_semitones} st` : "") + (lane.reverse ? " · reversed" : "") + (lane.choke ? ` · choke ${lane.choke}` : "");
  const sl = lane.slice;
  if (!sl) return String(lane.sample ?? "").split("/").pop() + tune;
  const start = (sl.start_beats ?? 0) + (sl.chop ? 1 : 0);
  const where = sl.chop ? `of chop ${sl.chop} (beat ${+start.toFixed(3)}` : `of ${sl.source} (bar ${sl.start_downbeat}${sl.start_beats ? ` + ${+sl.start_beats.toFixed(3)}` : ""}`;
  return `slice ${where}, ${+sl.length_beats.toFixed(3)} b)${sl.speed === "source" ? " · source speed" : ""}${tune}`;
}
