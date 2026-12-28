// Keyboard shortcuts (global, ignored while typing).

import { isTypingTarget } from "../hooks/hooks";
import type { Store } from "../state/store";

export const SHORTCUTS: [string[], string][] = [
  [["Space"], "Play / pause"],
  [["S"], "Switch between A and B (at the same point)"],
  [["A"], "Listen to A"],
  [["B"], "Listen to B"],
  [["X", "Y"], "Blind mode: listen to X or Y"],
  [["L"], "Loop on/off (drag over the waveform to pick bars)"],
  [["←", "→"], "One beat back / forward"],
  [["⇧ ←", "⇧ →"], "One bar back / forward"],
  [["M"], "Comment at the point that is playing (Enter sends)"],
  [["1", "…", "9"], "Jump to version 1…9"],
  [["↑", "↓"], "Volume"],
  [["?"], "This help"],
];


/** Global shortcuts. Ignored while typing (inputs, textareas). */
export function handleKey(store: Store, e: KeyboardEvent, openHelp: () => void): boolean {
  if (e.ctrlKey || e.metaKey || e.altKey) return false;
  if (isTypingTarget(e.target)) return false;
  // sliders keep their own arrow keys
  if (e.key.startsWith("Arrow") && (e.target as HTMLInputElement | null)?.type === "range") return false;
  const s = store.state;
  const k = e.key;
  // Let real buttons handle Space/Enter themselves only for non-transport keys.
  switch (k) {
    case " ":
    case "Spacebar":
      store.togglePlay();
      return true;
    case "s":
    case "S":
      void (s.blind ? store.flipBlind() : store.flip());
      return true;
    case "a":
    case "A":
      if (!s.blind) void store.hearSide("a");
      return true;
    case "b":
    case "B":
      if (!s.blind) void store.hearSide("b");
      return true;
    case "x":
    case "X":
      if (s.blind) void store.hearBlind("x");
      return !!s.blind;
    case "y":
    case "Y":
      if (s.blind) void store.hearBlind("y");
      return !!s.blind;
    case "l":
    case "L":
      store.toggleLoop();
      return true;
    case "m":
    case "M":
      store.openDraft();
      return true;
    case "ArrowLeft":
      store.seekBy(-1, e.shiftKey ? "bar" : "beat");
      return true;
    case "ArrowRight":
      store.seekBy(1, e.shiftKey ? "bar" : "beat");
      return true;
    case "ArrowUp":
      store.setVolume(s.volume + 0.05);
      return true;
    case "ArrowDown":
      store.setVolume(s.volume - 0.05);
      return true;
    case "?":
      openHelp();
      return true;
    case "Escape":
      if (s.draft) {
        store.closeDraft();
        return true;
      }
      return false;
    default:
      if (/^[1-9]$/.test(k) && !s.blind) {
        const v = store.versionAt(Number(k));
        if (v) void store.listen(v);
        return true;
      }
      return false;
  }
}

