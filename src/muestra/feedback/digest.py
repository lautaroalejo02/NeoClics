"""One readable line per feedback event, for the agent (WP16).

Selection-anchored requests ("Ask the agent" in the editor) say exactly
what the human pointed at, where, and the song.edit op/paths that act on it.
"""

from __future__ import annotations

import json
import math
import re

from ..schemas.feedback import CommentEvent

__all__ = ["event_line", "suggested_ops"]


def _bars(sel) -> str:
    # The UI label may already name the bars (also in older, Spanish-labelled events).
    if sel.start_beat is None or re.search(r"\b(bars?|compás|compases)\b", sel.label):
        return ""
    a = math.floor((sel.start_beat - 1) / 4) + 1
    b = math.ceil(((sel.end_beat or sel.start_beat + 1) - 1) / 4)
    return f"bar {a}" if b <= a else f"bars {a} to {b}"


def suggested_ops(e: CommentEvent) -> list[dict]:
    """The song.edit op that REMOVES/targets the selection, as a starting point."""
    sel = e.selection
    if sel is None or sel.track is None:
        return []
    ops: list[dict] = []
    for h in sel.hits:
        if h.step is not None:
            ops.append(
                {
                    "op": "hit",
                    "track": sel.track,
                    "lane": h.lane,
                    "bar": h.bar,
                    "step": h.step,
                    "velocity": None,
                }
            )
        elif h.index is not None:
            ops.append({"op": "remove", "path": f"tracks.{sel.track}.pattern.hits[{h.index}]"})
    for c in sel.clips:
        if c.instance is not None:
            ops.append(
                {
                    "op": "set",
                    "path": f"tracks.{sel.track}.clips[{c.clip}].instances.{c.instance}",
                    "value": {"mute": True},
                }
            )
        else:
            ops.append({"op": "remove", "path": f"tracks.{sel.track}.clips[{c.clip}]"})
    for n in sorted(sel.notes, key=lambda n: -n.index):
        if n.phrase is None:
            ops.append({"op": "remove", "path": f"tracks.{sel.track}.notes[{n.index}]"})
    return ops


def event_line(e) -> str:
    ts = e.ts.strftime("%Y-%m-%d %H:%M:%S")
    if e.type == "rating":
        return f"{ts} rating {e.version}: {'like' if e.value == 'like' else 'dislike'}"
    if e.type == "ab_choice":
        return f"{ts} A/B {e.a} vs {e.b}: chose {e.winner}"
    if e.type == "chop_choice":
        return f"{ts} chose chop {e.candidate_id} (already in song.yaml)"
    where = []
    if e.version:
        where.append(e.version)
    if e.at_s is not None:
        where.append(f"{e.at_s:.1f} s")
    sel = e.selection
    if sel is None:
        if e.track:
            where.append(f"track {e.track}")
        return f'{ts} comment [{" · ".join(where)}]: "{e.text}"'
    where.append(sel.label)
    if bars := _bars(sel):
        where.append(bars)
    line = f'{ts} REQUEST ABOUT A SELECTION [{" · ".join(where)}]: "{e.text}"'
    parts = []
    if sel.paths:
        parts.append("points at " + ", ".join(sel.paths[:8]) + (" …" if len(sel.paths) > 8 else ""))
    if e.song_revision:
        parts.append(f"song at revision {e.song_revision} (song.state)")
    ops = suggested_ops(e)
    if ops:
        parts.append(
            "to remove exactly that: song.edit ops="
            + json.dumps(ops[:6], ensure_ascii=False, separators=(",", ":"))
        )
    if sel.source_s:
        parts.append(f"source {sel.source} {sel.source_s[0]:.2f}-{sel.source_s[1]:.2f} s")
    if sel.take:
        parts.append(
            f"it is pads take {sel.take}: read it with pads.take_get(take_id={sel.take}); "
            "to place it or clean it up in the song, pads.commit (quantize, cleanup) or song.edit "
            "on the hits it already placed"
        )
    if sel.pad:
        parts.append(
            f"it is pad {sel.pad.key} of bank {sel.pad.bank}"
            + (f" ('{sel.pad.name}')" if sel.pad.name else "")
            + ": pads.get shows it; change it with pads.save_banks"
        )
    return line + ("\n    " + "; ".join(parts) if parts else "")
