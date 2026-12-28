"""Musical description of a song diff, in English (WP5).

:func:`describe_song` turns the change between two songs into sentences the
way a producer would say them ("Pitched chop c1 up a semitone", "Turned the
bass down 2 dB", "The kick goes from quarter notes to a syncopated pattern in
bar 4"), not as field names. Rules:

* **Grouped**: a new track is one sentence, not thirty; an fx added together
  with its automation is one sentence ("Added a low-pass filter automated
  from 800 Hz to 18 kHz over bars 1 to 4 on the sample"); automation of a
  removed/added track or fx is folded into that sentence.
* **Musical**: drum patterns are described rhythmically (quarter notes,
  eighth notes, offbeats, syncopation), notes as added/removed/transposed,
  delays in note values, filters as "opened/closed".
* **Total**: every field family of the song schema has a phrase; anything
  unanticipated (a field added to the schema later) still gets a readable
  generic sentence instead of being dropped.

It works on the same id-matched alignment as :mod:`muestra.versions.diff`,
so inserting or reordering things produces no phantom sentences.
"""

# ruff: noqa: E501  (phrase tables: long f-strings read better unbroken)

from __future__ import annotations

import math
import re
from collections import Counter
from typing import TYPE_CHECKING, Any

from ..schemas.song import BEATS_PER_BAR, parse_automation_target, parse_steps
from .diff import CLIPS, NOTES, PLACEMENTS, align_items, fx_alignment, same

if TYPE_CHECKING:
    from ..schemas.song import Song

__all__ = ["describe_song", "musical_summary"]

_EPS = 1e-9


# ---------------------------------------------------------------------------
# small formatting helpers
# ---------------------------------------------------------------------------


def _f(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _n(v: Any) -> str:
    """Compact number: 18000.0 -> '18000', 0.60 -> '0.6', -2 -> '-2'."""
    if v is None:
        return "nothing"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        s = f"{float(v):.3f}".rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s
    return str(v)


def _hz(v: Any) -> str:
    x = _f(v)
    return f"{_n(x / 1000)} kHz" if abs(x) >= 1000 else f"{_n(x)} Hz"


def _val(leaf: str, v: Any) -> str:
    """A value with the unit its parameter name implies."""
    if leaf.endswith("_hz") or leaf == "centre_frequency_hz":
        return _hz(v)
    if leaf.endswith("_db"):
        return f"{_n(v)} dB"
    if leaf.endswith("_ms"):
        return f"{_n(v)} ms"
    if leaf.endswith("_beats"):
        return f"{_n(v)} beats"
    if leaf == "target_lufs":
        return f"{_n(v)} LUFS"
    return _n(v)


def _plural(n: float, one: str, many: str) -> str:
    return one if abs(n - 1) < _EPS else many


def _count(n: float, one: str, many: str | None = None) -> str:
    """'1 bar', '2 bars' (regular plural unless ``many`` is given)."""
    return f"{_n(n)} {_plural(n, one, many or one + 's')}"


def _beats(n: float) -> str:
    if abs(n - 0.5) < _EPS:
        return "half a beat"
    if abs(n - 1) < _EPS:
        return "one beat"
    return f"{_n(n)} beats"


def _semitones(n: float) -> str:
    n = abs(n)
    if abs(n - 1) < _EPS:
        return "a semitone"
    if abs(n - 0.5) < _EPS:
        return "half a semitone"
    return f"{_n(n)} semitones"


def _bare(np: str) -> str:
    """'the kick' -> 'kick' (drop the article)."""
    head, _, rest = np.partition(" ")
    return rest if head == "the" else np


#: nouns that take a plural verb ("the drums now enter")
_PLURAL_NOUNS = {"drums", "hi-hats", "vocals", "chords", "keys", "strings", "samples", "effects"}


def _v(np: str, verb: str) -> str:
    """Agree a third-person verb with its subject: 'enters' -> 'enter' for 'the drums'."""
    return verb[:-1] if _bare(np.split(" (")[0]) in _PLURAL_NOUNS else verb


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _base(ref: Any) -> str:
    """'presets/slap-bass-01.fxp' -> 'slap-bass-01'."""
    s = str(ref).rsplit("/", 1)[-1]
    return s.rsplit(".", 1)[0] if "." in s else s


def _bar_of(beat: float) -> int:
    return int(math.floor((beat - 1) / BEATS_PER_BAR + _EPS)) + 1


def _bars_text(lo: int, hi: int) -> str:
    if lo == hi:
        return f"bar {lo}"
    if hi == lo + 1:
        return f"bars {lo} and {hi}"
    return f"bars {lo} to {hi}"


def _bar_list(bars: list[int]) -> str:
    bars = sorted(bars)
    if len(bars) == 1:
        return f"bar {bars[0]}"
    if bars == list(range(bars[0], bars[-1] + 1)):
        return _bars_text(bars[0], bars[-1])
    return "bars " + ", ".join(str(b) for b in bars[:-1]) + f" and {bars[-1]}"


# ---------------------------------------------------------------------------
# vocabulary
# ---------------------------------------------------------------------------

#: track id -> noun phrase (Spanish ids are accepted as aliases)
_TRACK_NOUNS = {
    "drums": "the drums",
    "drum": "the drums",
    "bateria": "the drums",
    "kick": "the kick",
    "bombo": "the kick",
    "snare": "the snare",
    "hats": "the hi-hats",
    "hat": "the hi-hat",
    "bass": "the bass",
    "bajo": "the bass",
    "vocals": "the vocals",
    "vocal": "the vocals",
    "vox": "the vocals",
    "voz": "the vocals",
    "chords": "the chords",
    "keys": "the keys",
    "piano": "the piano",
    "guitar": "the guitar",
    "guitarra": "the guitar",
    "lead": "the lead",
    "pad": "the pad",
    "arp": "the arpeggio",
    "perc": "the percussion",
    "strings": "the strings",
    "brass": "the brass",
    "melody": "the melody",
    "melodia": "the melody",
    "sample": "the sample",
    "samples": "the samples",
    "loop": "the loop",
    "chop": "the chop",
    "rhodes": "the Rhodes",
    "organ": "the organ",
    "organo": "the organ",
    "synth": "the synth",
    "fx": "the effects",
}

_LANE_NOUNS = {
    "kick": "the kick",
    "bd": "the kick",
    "bombo": "the kick",
    "snare": "the snare",
    "sd": "the snare",
    "caja": "the snare",
    "clap": "the clap",
    "hat": "the hi-hat",
    "hihat": "the hi-hat",
    "hh": "the hi-hat",
    "chat": "the closed hi-hat",
    "ch": "the closed hi-hat",
    "ohat": "the open hi-hat",
    "oh": "the open hi-hat",
    "ride": "the ride",
    "crash": "the crash",
    "tom": "the tom",
    "rim": "the rim",
    "shaker": "the shaker",
    "perc": "the percussion",
    "cowbell": "the cowbell",
    "conga": "the conga",
    "tamb": "the tambourine",
    "clave": "the clave",
}

#: fx type -> (indefinite, definite, bare name)
_FX_NOUNS = {
    "highpass": ("a high-pass filter", "the high-pass filter", "high-pass filter"),
    "lowpass": ("a low-pass filter", "the low-pass filter", "low-pass filter"),
    "sidechain": ("a sidechain", "the sidechain", "sidechain"),
    "compressor": ("a compressor", "the compressor", "compressor"),
    "limiter": ("a limiter", "the limiter", "limiter"),
    "gain": ("a gain stage", "the gain stage", "gain stage"),
    "reverb": ("a reverb", "the reverb", "reverb"),
    "delay": ("a delay", "the delay", "delay"),
    "chorus": ("a chorus", "the chorus", "chorus"),
    "phaser": ("a phaser", "the phaser", "phaser"),
    "saturation": ("a saturator", "the saturator", "saturator"),
    "plugin": ("a plugin", "the plugin", "plugin"),
}

_PARAM_NOUNS = {
    "cutoff_hz": "the cutoff",
    "gain_db": "the gain",
    "depth": "the depth",
    "threshold_db": "the threshold",
    "ratio": "the ratio",
    "ceiling_db": "the ceiling",
    "drive_db": "the drive",
    "wet_level": "the reverb level",
    "dry_level": "the dry level",
    "room_size": "the room size",
    "damping": "the damping",
    "width": "the stereo width",
    "time_beats": "the time",
    "feedback": "the feedback",
    "mix": "the mix",
    "rate_hz": "the rate",
    "attack_ms": "the attack",
    "release_ms": "the release",
    "knee_db": "the knee",
    "makeup_gain_db": "the makeup gain",
    "centre_delay_ms": "the centre delay",
    "centre_frequency_hz": "the centre frequency",
}

_NOTE_VALUES = {
    0.25: "sixteenth notes",
    0.5: "eighth notes",
    0.75: "dotted eighth notes",
    1.0: "quarter notes",
    1.5: "dotted quarter notes",
    2.0: "half notes",
    3.0: "dotted half notes",
    4.0: "whole notes",
}

_STEM_OF = {
    "drums": "the drums",
    "bass": "the bass",
    "vocals": "the vocals",
    "other": "the other instruments",
    "mix": "the full mix",
}


def _track_np(tid: str) -> str:
    np = _TRACK_NOUNS.get(tid)
    if np:
        return np
    head = re.split(r"[-_0-9]", tid)[0]
    if head in _TRACK_NOUNS and head != tid:
        return f"{_TRACK_NOUNS[head]} ({tid})"
    return f"track {tid}"


def _lane_np(lane: str) -> str:
    np = _LANE_NOUNS.get(lane)
    if np:
        return np
    head = re.split(r"[-_0-9]", lane)[0]
    if head in _LANE_NOUNS and head != lane:
        return f"{_LANE_NOUNS[head]} ({lane})"
    return f"lane {lane}"


def _lane_in(lane: str, track_np: str) -> str:
    """'the clap on the drums', but just 'the kick' for lane kick on track kick
    (never 'the kick on the kick')."""
    lane_np = _lane_np(lane)
    if _bare(track_np).startswith(_bare(lane_np)):  # kick/kick, hat/hats, kick/kick2
        return track_np
    return f"{lane_np} on {track_np}"


def _scope_np(tid: str | None) -> str:
    return "the master" if tid is None else _track_np(tid)


def _fx_kind(fx: dict) -> tuple[str, str, str]:
    t = str(fx.get("type"))
    ind, dfn, bare = _FX_NOUNS.get(t, (f"a {t} fx", f"the {t} fx", f"{t} fx"))
    if t == "plugin" and fx.get("plugin"):
        ind = f"a plugin ({fx['plugin']})"
        dfn = f"the plugin {fx['plugin']}"
    return ind, dfn, bare


def _fx_def(fx: dict, chain: list[dict]) -> str:
    """'the low-pass filter' (+ its id when the chain has several of that type)."""
    _, dfn, _ = _fx_kind(fx)
    if fx.get("id") and sum(1 for f in chain if f.get("type") == fx.get("type")) > 1:
        return f"{dfn} '{fx['id']}'"
    return dfn


def _note_value(beats: float) -> str:
    for k, name in _NOTE_VALUES.items():
        if abs(beats - k) < 1e-6:
            return name
    return f"{_n(beats)} beats"


# ---------------------------------------------------------------------------
# rhythm
# ---------------------------------------------------------------------------

_SUBDIV = {0.25: "e", 0.5: "and", 0.75: "a"}


def _hit_positions(steps: str, spp: int) -> list[list[float]]:
    """Per bar, the beat positions (0-based within the bar) of every hit."""
    vel = parse_steps(steps)
    bars = max(1, len(vel) // spp)
    out: list[list[float]] = []
    for bar in range(bars):
        chunk = vel[bar * spp : (bar + 1) * spp]
        out.append([i * BEATS_PER_BAR / spp for i, v in enumerate(chunk) if v is not None])
    return out


def _rhythm_name(pos: list[float], spp: int) -> str:
    if not pos:
        return "silence"
    s = set(round(p, 6) for p in pos)
    whole = [p for p in s if abs(p - round(p)) < _EPS]
    if s == {0.0, 1.0, 2.0, 3.0}:
        return "quarter notes"
    if s == {0.5, 1.5, 2.5, 3.5}:
        return "offbeats"
    if s == {i * 0.5 for i in range(8)}:
        return "eighth notes"
    if len(s) == 16 and all(abs(p * 4 - round(p * 4)) < _EPS for p in s):
        return "sixteenth notes"
    if spp % 3 == 0 and len(s) == 12 and all(abs(p * 3 - round(p * 3)) < _EPS for p in s):
        return "triplets"
    if len(whole) == len(s):
        if s == {1.0, 3.0}:
            return "beats 2 and 4"
        if s == {0.0, 2.0}:
            return "beats 1 and 3"
        beats = sorted(int(p) + 1 for p in s)
        if len(beats) == 1:
            return f"a hit on beat {beats[0]}"
        return "hits on beats " + ", ".join(map(str, beats[:-1])) + f" and {beats[-1]}"
    return "a syncopated pattern"


def _step_pos(pos: float) -> str:
    beat = int(pos + _EPS) + 1
    frac = round(pos - int(pos + _EPS), 6)
    if abs(frac) < _EPS:
        return f"beat {beat}"
    sub = _SUBDIV.get(frac)
    return f"the '{sub}' of {beat}" if sub else f"beat {beat}.{round(frac * 100):02d}"


def _join(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f" and {items[-1]}"


def _steps_change(
    lane: str, tid: str, at_bar: int, va: str, vb: str, spp_a: int, spp_b: int
) -> list[str]:
    """Sentences for one lane whose steps changed."""
    lane_np = _lane_np(lane)
    subj = _cap(lane_np)
    if spp_a != spp_b or len(parse_steps(va)) != len(parse_steps(vb)):
        names_b = [_rhythm_name(p, spp_b) for p in _hit_positions(vb, spp_b)]
        return [f"Redid the pattern of {lane_np}: it now plays {names_b[0]}"]
    va_vel, vb_vel = parse_steps(va), parse_steps(vb)
    pa, pb = _hit_positions(va, spp_a), _hit_positions(vb, spp_b)
    nbars = len(pa)
    groups: dict[tuple, list[int]] = {}
    for k in range(nbars):
        lo, hi = k * spp_a, (k + 1) * spp_a
        if va_vel[lo:hi] == vb_vel[lo:hi]:
            continue
        ca, cb = _rhythm_name(pa[k], spp_a), _rhythm_name(pb[k], spp_b)
        if ca != cb:
            key = ("class", ca, cb)
        else:
            adds = [_step_pos(p) for p in pb[k] if p not in pa[k]]
            rem = [_step_pos(p) for p in pa[k] if p not in pb[k]]
            hard, soft = [], []
            for i in range(lo, hi):
                x, y = va_vel[i], vb_vel[i]
                if x is not None and y is not None and abs(x - y) > _EPS:
                    (hard if y > x else soft).append(_step_pos((i - lo) * BEATS_PER_BAR / spp_a))
            key = ("detail", tuple(adds), tuple(rem), tuple(hard), tuple(soft))
        groups.setdefault(key, []).append(k + 1)
    if not groups:
        return [f"Changed the pattern of {lane_np}"]
    if len(groups) > 3:
        return [
            f"Rewrote the pattern of {lane_np} (changes in {_count(sum(map(len, groups.values())), 'bar')})"
        ]
    out: list[str] = []
    for key, bars in groups.items():
        where = ""
        if nbars > 1 and len(bars) < nbars:
            suffix = " of the pattern" if at_bar > 1 else ""
            where = f" in {_bar_list(bars)}{suffix}"
        if key[0] == "class":
            out.append(f"{subj} goes from {key[1]} to {key[2]}{where}")
        else:
            _, adds, rem, hard, soft = key
            acts: list[str] = []
            if adds:
                acts.append(
                    ("added a hit on " if len(adds) == 1 else "added hits on ") + _join(list(adds))
                )
            if rem:
                acts.append(
                    ("removed the hit on " if len(rem) == 1 else "removed the hits on ")
                    + _join(list(rem))
                )
            if hard:
                acts.append("harder hits on " + _join(list(hard)))
            if soft:
                acts.append("softer hits on " + _join(list(soft)))
            out.append(f"On {lane_np}: {'; '.join(acts)}{where}")
    return out


# ---------------------------------------------------------------------------
# automation helpers
# ---------------------------------------------------------------------------


def _bar_span(points: list) -> str:
    """'over bars 1 to 4' for points at bars 1 and 5 (bar 5 = start of bar 5)."""
    first, last = _f(points[0][0]), _f(points[-1][0])
    if abs(first - round(first)) < _EPS and abs(last - round(last)) < _EPS:
        lo, hi = int(round(first)), int(round(last)) - 1
        return "over " + _bars_text(lo, max(lo, hi))
    return f"between bar {_n(first)} and bar {_n(last)}"


def _auto_values(leaf: str, auto: dict) -> str:
    pts = auto["points"]
    txt = f"from {_val(leaf, pts[0][1])} to {_val(leaf, pts[-1][1])}"
    if len(pts) > 2:
        txt += f" through {_count(len(pts) - 2, 'intermediate point')}"
    return txt


def _curve_note(auto: dict) -> str:
    return {"step": " (stepped)", "exp": "", "lin": ""}.get(auto.get("curve", "lin"), "")


# ---------------------------------------------------------------------------
# the describer
# ---------------------------------------------------------------------------


class _Describer:
    def __init__(self, a: Song, b: Song) -> None:
        self.a, self.b = a, b
        self.da = a.model_dump(mode="json")
        self.db = b.model_dump(mode="json")
        self.a_tracks = {t["id"]: t for t in self.da.get("tracks", [])}
        self.b_tracks = {t["id"]: t for t in self.db.get("tracks", [])}
        self.a_auto = {x["target"]: x for x in self.da.get("automation", [])}
        self.b_auto = {x["target"]: x for x in self.db.get("automation", [])}
        self.consumed: set[str] = set()

    # -- automation bookkeeping ------------------------------------------------

    def _targets_for(self, scope: str, tid: str | None, fxid: str | None = None) -> list[str]:
        """Automation targets (in a or b) addressing a track/master, optionally one fx."""
        out: list[str] = []
        for t in [*self.b_auto, *(t for t in self.a_auto if t not in self.b_auto)]:
            parsed = parse_automation_target(t)
            if parsed is None:
                continue
            sc, ptid, pfx, _param = parsed
            if sc != scope or ptid != tid:
                continue
            if fxid is not None and pfx != fxid:
                continue
            out.append(t)
        return out

    def _auto_noun(self, target: str) -> str:
        parsed = parse_automation_target(target)
        if parsed is None:
            return f"'{target}'"
        scope, tid, fxid, param = parsed
        owner = _scope_np(tid) if scope == "tracks" else "the master"
        if fxid is None:
            if param == "gain_db":
                return f"the volume of {owner}"
            return f"the pan of {owner}"
        chain = self._chain(tid)
        fx = next((f for f in chain if f.get("id") == fxid), {"type": "plugin", "id": fxid})
        dfn = _fx_def(fx, chain)
        if param.startswith("params."):
            return f"the '{param[7:]}' parameter of {dfn} on {owner}"
        noun = _PARAM_NOUNS.get(param, f"'{param}'")
        return f"{noun} of {dfn} on {owner}"

    def _chain(self, tid: str | None) -> list[dict]:
        if tid is None:
            return (
                (self.db.get("master") or {}).get("fx")
                or (self.da.get("master") or {}).get("fx")
                or []
            )
        t = self.b_tracks.get(tid) or self.a_tracks.get(tid) or {}
        return t.get("fx") or []

    def _auto_sentences(self, targets: list[str]) -> list[str]:
        out: list[str] = []
        for t in targets:
            self.consumed.add(t)
            xa, xb = self.a_auto.get(t), self.b_auto.get(t)
            leaf = t.rsplit(".", 1)[-1]
            noun = self.auto_noun_cached(t)
            if xa is None and xb is not None:
                out.append(
                    f"Automated {noun} {_auto_values(leaf, xb)} {_bar_span(xb['points'])}"
                    + _curve_note(xb)
                )
            elif xb is None and xa is not None:
                out.append(f"Removed the automation of {noun}")
            elif xa is not None and xb is not None and not same(xa, xb):
                if not same(xa["points"], xb["points"]):
                    out.append(
                        f"Redid the automation of {noun}: it now goes {_auto_values(leaf, xb)} "
                        f"{_bar_span(xb['points'])}"
                    )
                if xa.get("curve") != xb.get("curve"):
                    names = {"lin": "a linear", "exp": "an exponential", "step": "a stepped"}
                    curve = xb.get("curve")
                    out.append(
                        f"The automation of {noun} now has {names.get(curve, f'a {curve}')} curve"
                    )
        return out

    def auto_noun_cached(self, target: str) -> str:
        return self._auto_noun(target)

    # -- top level -------------------------------------------------------------------

    def run(self) -> list[str]:
        out: list[str] = []
        out += self._meta()
        out += self._sources()
        out += self._chops()
        out += self._phrases()
        out += self._tracks()
        out += self._master()
        leftover = [
            t
            for t in [*self.b_auto, *(t for t in self.a_auto if t not in self.b_auto)]
            if t not in self.consumed
        ]
        out += self._auto_sentences(leftover)
        seen: set[str] = set()
        return [s for s in out if not (s in seen or seen.add(s))]

    # -- meta / sources / chops ------------------------------------------------

    def _meta(self) -> list[str]:
        a, b = self.da["meta"], self.db["meta"]
        out: list[str] = []
        for k in sorted(set(a) | set(b)):
            va, vb = a.get(k), b.get(k)
            if same(va, vb):
                continue
            if k == "bpm":
                word = "Raised" if _f(vb) > _f(va) else "Lowered"
                out.append(f"{word} the tempo from {_n(va)} to {_n(vb)} BPM")
            elif k == "key":
                out.append(f"Changed the key from {va} to {vb}")
            elif k == "length_bars":
                word = "Lengthened" if _f(vb) > _f(va) else "Shortened"
                out.append(f"{word} the song from {_n(va)} to {_n(vb)} bars")
            elif k == "title":
                out.append(f"Renamed the song to '{vb}'")
            elif k == "seed":
                out.append(
                    f"Changed the seed from {_n(va)} to {_n(vb)} (changes everything random)"
                )
            else:
                out.append(f"Changed the song's {k} from {_n(va)} to {_n(vb)}")
        return out

    def _sources(self) -> list[str]:
        a = {s["id"]: s for s in self.da.get("sources", [])}
        b = {s["id"]: s for s in self.db.get("sources", [])}
        out: list[str] = []
        for sid in [*b, *(s for s in a if s not in b)]:
            xa, xb = a.get(sid), b.get(sid)
            if xa is None:
                out.append(f"Added source {sid} ({xb['file']})")
            elif xb is None:
                out.append(f"Removed source {sid}")
            elif not same(xa, xb):
                out.append(f"Source {sid} now points to '{xb['file']}' (was '{xa['file']}')")
        return out

    def _chops(self) -> list[str]:
        a = {c["id"]: c for c in self.da.get("chops", [])}
        b = {c["id"]: c for c in self.db.get("chops", [])}
        out: list[str] = []
        for cid in [*b, *(c for c in a if c not in b)]:
            ca, cb = a.get(cid), b.get(cid)
            if ca is None:
                stem = _STEM_OF.get(cb.get("stem"), cb.get("stem"))
                out.append(
                    f"Added chop {cid}: {_n(cb['length_beats'])} beats of {stem} from "
                    f"{cb['source']} (from downbeat {cb['start_downbeat']})"
                )
            elif cb is None:
                out.append(f"Removed chop {cid}")
            else:
                out += self._chop_change(cid, ca, cb)
        return out

    # -- phrases (WP12) ---------------------------------------------------------

    def _phrases(self) -> list[str]:
        a = {p["id"]: p for p in self.da.get("phrases", [])}
        b = {p["id"]: p for p in self.db.get("phrases", [])}
        out: list[str] = []
        for pid in [*b, *(p for p in a if p not in b)]:
            pa, pb = a.get(pid), b.get(pid)
            np = f"phrase {pid}"
            if pa is None:
                out.append(
                    f"Wrote {np} ({_count(pb['length_bars'], 'bar')}, "
                    f"{_count(len(pb['notes']), 'note')})"
                )
            elif pb is None:
                out.append(f"Deleted {np}")
            else:
                if pa.get("length_bars") != pb.get("length_bars"):
                    out.append(
                        f"{_cap(np)} now lasts {_count(pb['length_bars'], 'bar')} "
                        f"(was {pa['length_bars']})"
                    )
                # bars inside a phrase are the phrase's own, not the song's
                out += [
                    s.replace(" in bar ", " in its bar ").replace(" in bars ", " in its bars ")
                    for s in self._notes(np, pa["notes"], pb["notes"])
                ]
        return out

    def _phrase_len(self, song: dict, pid: str) -> int | None:
        for p in song.get("phrases", []):
            if p["id"] == pid:
                return int(p["length_bars"])
        return None

    def _placement_text(self, song: dict, t: dict, pl: dict, np: str = "") -> str:
        """'repeats phrase riff (2 bars) from bar 5 to the end'; the verb agrees with ``np``."""
        length = self._phrase_len(song, pl["phrase"])
        size = f" ({_count(length, 'bar')})" if length else ""
        at = pl.get("at_bar") or t.get("at_bar", 1)
        if pl.get("repeat") is None:
            span = (
                "to the end"
                if t.get("until_bar") is None
                else (f"through bar {int(t['until_bar']) - 1}")
            )
            how = f"{_v(np, 'repeats')} phrase {pl['phrase']}{size} from bar {at} {span}"
        elif pl["repeat"] == 1:
            how = f"{_v(np, 'plays')} phrase {pl['phrase']}{size} at bar {at}"
        else:
            how = f"{_v(np, 'repeats')} phrase {pl['phrase']}{size} {pl['repeat']} times from bar {at}"
        if pl.get("transpose_semitones"):
            d = pl["transpose_semitones"]
            how += f", {_semitones(d)} {'up' if d > 0 else 'down'}"
        return how

    def _placements(self, tid: str, np: str, a: dict, b: dict) -> list[str]:
        pa, pb = a.get("phrases") or [], b.get("phrases") or []
        al = align_items(pa, pb, PLACEMENTS)
        out: list[str] = []
        for ib in al.added:
            out.append(f"{_cap(np)} now {self._placement_text(self.db, b, pb[ib], np)}")
        for ia in al.removed:
            out.append(f"{_cap(np)} no longer {_v(np, 'plays')} phrase {pa[ia]['phrase']}")
        for _ia, ib in al.modified(pa, pb):
            out.append(f"{_cap(np)} now {self._placement_text(self.db, b, pb[ib], np)}")
        return out

    def _chop_change(self, cid: str, a: dict, b: dict) -> list[str]:
        out: list[str] = []
        for k in sorted((set(a) | set(b)) - {"id", "warp"}):
            va, vb = a.get(k), b.get(k)
            if same(va, vb):
                continue
            if k == "stem":
                out.append(f"Chop {cid} now cuts from {_STEM_OF.get(vb, vb)}")
            elif k == "source":
                out.append(f"Chop {cid} now cuts from source {vb}")
            elif k == "start_downbeat":
                out.append(f"Moved the start of chop {cid} from downbeat {va} to {vb}")
            elif k == "start_offset_beats":
                d = _f(vb) - _f(va)
                word = "later" if d > 0 else "earlier"
                out.append(f"Moved the start of chop {cid} {_beats(abs(d))} {word}")
            elif k == "length_beats":
                word = "Lengthened" if _f(vb) > _f(va) else "Shortened"
                out.append(f"{word} chop {cid} from {_n(va)} to {_n(vb)} beats")
            elif k == "fade_ms":
                out.append(f"Changed the fade of chop {cid} from {_n(va)} to {_n(vb)} ms")
            else:
                out.append(f"Changed {k} of chop {cid} from {_n(va)} to {_n(vb)}")
        wa, wb = a.get("warp") or {}, b.get("warp") or {}
        for k in sorted(set(wa) | set(wb)):
            va, vb = wa.get(k), wb.get(k)
            if same(va, vb):
                continue
            if k == "pitch_semitones":
                d = _f(vb) - _f(va)
                word = "up" if d > 0 else "down"
                tail = f" (now at {_n(vb)})" if abs(_f(va)) > _EPS else ""
                out.append(f"Pitched chop {cid} {word} {_semitones(d)}{tail}")
            elif k == "mode":
                what = (
                    "resample (pitch follows tempo, like vinyl)"
                    if vb == "resample"
                    else "stretch (keeps the pitch)"
                )
                out.append(f"Switched chop {cid} to {what}")
            else:
                out.append(f"Changed {k} of the warp of chop {cid} from {_n(va)} to {_n(vb)}")
        return out

    # -- tracks ------------------------------------------------------------------------

    def _tracks(self) -> list[str]:
        out: list[str] = []
        common_a = [t for t in self.a_tracks if t in self.b_tracks]
        common_b = [t for t in self.b_tracks if t in self.a_tracks]
        if common_a != common_b:
            out.append("Reordered the tracks")
        for tid in [*self.b_tracks, *(t for t in self.a_tracks if t not in self.b_tracks)]:
            ta, tb = self.a_tracks.get(tid), self.b_tracks.get(tid)
            if ta is None:
                out.append(self._track_added(tid, tb))
            elif tb is None:
                out.append(self._track_removed(tid, ta))
            else:
                out += self._track_change(tid, ta, tb)
        return out

    def _track_summary(self, tb: dict) -> str:
        """What a track is, for 'Added <track> (<summary>)'."""
        if tb.get("clips") is not None:
            clips = tb["clips"]
            if not clips:
                return "no clips"
            chops = sorted({c["chop"] for c in clips if c.get("chop")})
            samples = sorted({_base(c["sample"]) for c in clips if c.get("sample")})
            bits = [f"chop {c}" for c in chops] + [f"sample {s}" for s in samples]
            return f"{_count(len(clips), 'clip')} ({_join(bits)})"
        if tb.get("pattern") is not None:
            lanes = [_bare(_lane_np(k)) for k in tb["pattern"]["lanes"]]
            return "drum pattern: " + _join(lanes)
        inst = tb.get("instrument") or {}
        bits = [f"instrument {inst.get('plugin', '?')}"]
        if inst.get("preset"):
            bits.append(f"preset {_base(inst['preset'])}")
        for pl in tb.get("phrases") or []:
            bits.append(self._placement_text(self.db, tb, pl))
        if tb.get("notes") is not None:
            bits.append(_count(len(tb["notes"]), "note"))
        elif tb.get("midi"):
            bits.append(f"MIDI {tb['midi']}")
        return ", ".join(bits)

    def _track_added(self, tid: str, tb: dict) -> str:
        s = f"Added {_track_np(tid)} ({self._track_summary(tb)})"
        fxs = [_fx_kind(f)[2] for f in tb.get("fx") or []]
        if fxs:
            s += ", with " + _join(fxs)
        autos = self._targets_for("tracks", tid)
        self.consumed.update(autos)
        if autos:
            s += f", plus {_count(len(autos), 'automation')}"
        if tb.get("mute"):
            s += " (muted)"
        return s

    def _track_removed(self, tid: str, ta: dict) -> str:
        for t in self._targets_for("tracks", tid):
            self.consumed.add(t)
        return f"Removed {_track_np(tid)}"

    def _track_change(self, tid: str, a: dict, b: dict) -> list[str]:
        np = _track_np(tid)
        out: list[str] = []
        # mixer
        if not same(a.get("gain_db"), b.get("gain_db")):
            d = _f(b["gain_db"]) - _f(a.get("gain_db"))
            out.append(f"Turned {np} {'up' if d > 0 else 'down'} {_n(abs(d))} dB")
        if not same(a.get("pan"), b.get("pan")):
            pa, pb = _f(a.get("pan")), _f(b.get("pan"))
            if abs(pb) < _EPS:
                out.append(f"Centred {np}")
            else:
                side = "right" if pb > 0 else "left"
                out.append(f"Panned {np} to the {side} ({_n(pa)} to {_n(pb)})")
        if a.get("mute") != b.get("mute"):
            out.append(f"{'Muted' if b.get('mute') else 'Unmuted'} {np}")
        if a.get("at_bar") != b.get("at_bar"):
            out.append(
                f"{_cap(np)} now {_v(np, 'enters')} at bar {b.get('at_bar')} (was bar {a.get('at_bar')})"
            )
        if a.get("until_bar") != b.get("until_bar"):
            if b.get("until_bar") is None:
                out.append(f"{_cap(np)} now {_v(np, 'plays')} to the end")
            else:
                out.append(
                    f"{_cap(np)} now {_v(np, 'plays')} through bar {int(b['until_bar']) - 1}"
                )
        out += self._auto_sentences(
            [t for t in self._targets_for("tracks", tid) if parse_automation_target(t)[2] is None]
        )
        # content
        ca, cb = a.get("clips"), b.get("clips")
        if ca is not None and cb is not None:
            out += self._clips(tid, np, ca, cb)
        elif (
            (ca is None) != (cb is None)
            or (a.get("pattern") is None) != (b.get("pattern") is None)
            or (a.get("instrument") is None) != (b.get("instrument") is None)
        ):
            out.append(
                f"{_cap(np)} changed type: from {self._kind(a)} to {self._kind(b)} "
                f"({self._track_summary(b)})"
            )
        pa, pb = a.get("pattern"), b.get("pattern")
        if pa is not None and pb is not None:
            out += self._pattern(tid, np, b.get("at_bar", 1), pa, pb)
        ia, ib = a.get("instrument"), b.get("instrument")
        if ia is not None and ib is not None:
            out += self._instrument(np, ia, ib)
        if a.get("midi") != b.get("midi") and (a.get("instrument") and b.get("instrument")):
            if a.get("midi") and b.get("midi"):
                out.append(f"{_cap(np)} now {_v(np, 'plays')} {b['midi']} (was {a['midi']})")
            elif b.get("midi"):
                out.append(
                    f"{_cap(np)} now {_v(np, 'plays')} the MIDI file {b['midi']} instead of written notes"
                )
            elif a.get("midi"):
                out.append(
                    f"{_cap(np)} now {_v(np, 'uses')} notes written in the song instead of {a['midi']}"
                )
        na, nb = a.get("notes"), b.get("notes")
        rewrote = self._rewrote_as_phrases(tid, np, a, b)
        out += rewrote
        if na is not None and nb is not None:
            out += self._notes(np, na, nb)
        if not rewrote and (a.get("phrases") or b.get("phrases")):
            out += self._placements(tid, np, a, b)
        out += self._fx_chain(tid, a.get("fx") or [], b.get("fx") or [])
        return out

    def _rewrote_as_phrases(self, tid: str, np: str, a: dict, b: dict) -> list[str]:
        """notes <-> phrases with the same expanded notes: say so, not 64 edits."""
        if bool(a.get("phrases")) == bool(b.get("phrases")):
            return []
        ta = next((t for t in self.a.tracks if t.id == tid), None)
        tb = next((t for t in self.b.tracks if t.id == tid), None)
        if ta is None or tb is None:
            return []
        xa, xb = self.a.track_notes(ta), self.b.track_notes(tb)
        if xa is None or xb is None:
            return []
        key = [(round(n.beat, 6), n.pitch, round(n.length_beats, 6), n.velocity) for n in xa]
        same_notes = key == [
            (round(n.beat, 6), n.pitch, round(n.length_beats, 6), n.velocity) for n in xb
        ]
        if b.get("phrases"):
            how = "; ".join(self._placement_text(self.db, b, pl) for pl in b["phrases"])
            s = f"Rewrote {np} with phrases: {how}"
        else:
            s = f"Rewrote {np} as individual notes ({_count(len(xb), 'note')})"
        s += " (sounds the same)" if same_notes else ""
        if not same_notes:
            s += f"; now {_count(len(xb), 'note')} in total (was {len(xa)})"
        return [s]

    @staticmethod
    def _kind(t: dict) -> str:
        if t.get("clips") is not None:
            return "clips"
        if t.get("pattern") is not None:
            return "drum pattern"
        return "instrument"

    # -- clips ---------------------------------------------------------------------------

    def _chop_len(self, c: dict) -> float | None:
        chop = next((x for x in self.db.get("chops", []) if x.get("id") == c.get("chop")), None)
        return chop.get("length_beats") if chop else None

    @staticmethod
    def _clip_what(c: dict) -> str:
        return f"chop {c['chop']}" if c.get("chop") else f"sample {_base(c.get('sample'))}"

    def _clips(self, tid: str, np: str, a: list[dict], b: list[dict]) -> list[str]:
        al = align_items(a, b, CLIPS)
        out: list[str] = []
        added, removed = [b[i] for i in al.added], [a[i] for i in al.removed]

        def where(c: dict) -> str:
            rep = f" (×{c['repeat']})" if c.get("repeat", 1) > 1 else ""
            off = (
                f" + {_n(c['offset_beats'])} beats" if abs(_f(c.get("offset_beats"))) > _EPS else ""
            )
            return f"at bar {c['at_bar']}{off}{rep}"

        if len(added) > 3:
            out.append(f"Added {len(added)} clips to {np}")
        else:
            for c in added:
                out.append(f"Added a clip of {self._clip_what(c)} {where(c)} on {np}")
        if len(removed) > 3:
            out.append(f"Removed {len(removed)} clips from {np}")
        else:
            for c in removed:
                out.append(f"Removed a clip of {self._clip_what(c)} at bar {c['at_bar']} from {np}")
        for ia, ib in al.modified(a, b):
            out += self._clip_change(np, a[ia], b[ib])
        return out

    def _clip_change(self, np: str, x: dict, y: dict) -> list[str]:
        what = self._clip_what(y)
        clip = f"the clip of {what} on {np}"
        out: list[str] = []
        for k in sorted((set(x) | set(y)) - {"warp"}):
            va, vb = x.get(k), y.get(k)
            if same(va, vb):
                continue
            if k == "at_bar":
                out.append(f"Moved the clip of {what} from bar {va} to {vb} on {np}")
            elif k == "offset_beats":
                d = _f(vb) - _f(va)
                out.append(f"Moved {clip} {_beats(abs(d))} {'later' if d > 0 else 'earlier'}")
            elif k == "repeat":
                out.append(f"{_cap(clip)} now repeats {_count(_f(vb), 'time')} (was {_n(va)})")
            elif k == "length_beats":
                full = self._chop_len(y)
                va_, vb_ = (full if va is None else va), (full if vb is None else vb)
                word = "Lengthened" if _f(vb_) > _f(va_) else "Shortened"
                out.append(f"{word} {clip} from {_n(va_)} to {_n(vb_)} beats")
            elif k in _CLIP_WP16:
                out += _clip_wp16(k, va, vb, what, np)
            elif k in ("chop", "sample"):
                out.append(
                    f"The clip at bar {y['at_bar']} on {np} now uses {self._clip_what(y)} "
                    f"(was {self._clip_what(x)})"
                )
            else:
                out.append(f"Changed {k} of {clip} from {_n(va)} to {_n(vb)}")
        wa, wb = x.get("warp") or {}, y.get("warp") or {}
        for k in sorted(set(wa) | set(wb)):
            va, vb = wa.get(k), wb.get(k)
            if same(va, vb):
                continue
            if k == "pitch_semitones":
                d = _f(vb) - _f(va)
                out.append(f"Pitched {clip} {'up' if d > 0 else 'down'} {_semitones(d)}")
            elif k == "mode":
                out.append(f"{_cap(clip)} now uses {vb} warp")
            else:
                out.append(f"Changed {k} of the warp of {clip}")
        return out

    # -- patterns / instruments / notes --------------------------------------------------

    def _pattern(self, tid: str, np: str, at_bar: int, a: dict, b: dict) -> list[str]:
        out: list[str] = []
        spp_a, spp_b = a.get("steps_per_bar", 16), b.get("steps_per_bar", 16)
        if spp_a != spp_b:
            out.append(f"The grid of {np} is now {spp_b} steps per bar (was {spp_a})")
        if a.get("bars") != b.get("bars"):
            out.append(
                f"The pattern of {np} now lasts {_count(b.get('bars', 1), 'bar')} "
                f"(was {a.get('bars')})"
            )
        if not same(a.get("swing"), b.get("swing")):
            sa, sb = _f(a.get("swing")), _f(b.get("swing"))
            if sa < _EPS:
                out.append(f"Added swing {_n(sb)} to {np}")
            elif sb < _EPS:
                out.append(f"Removed the swing from {np}")
            else:
                out.append(f"{'More' if sb > sa else 'Less'} swing on {np} ({_n(sa)} to {_n(sb)})")
        la, lb = a.get("lanes") or {}, b.get("lanes") or {}
        for lane in [*lb, *(k for k in la if k not in lb)]:
            x, y = la.get(lane), lb.get(lane)
            if x is None:
                pos = _rhythm_name(_hit_positions(y["steps"], spp_b)[0], spp_b)
                out.append(f"Added {_lane_in(lane, np)} ({pos}, {_lane_sound(y)})")
            elif y is None:
                lane_np = _lane_in(lane, np)
                out.append(
                    f"Removed {np}" if lane_np == np else f"Removed {_lane_np(lane)} from {np}"
                )
            elif not same(x, y):
                out += self._lane_change(tid, np, at_bar, lane, x, y, spp_a, spp_b)
                out += _override_change(lane, np, at_bar, a, b, x, y)
        out += _free_hits_change(np, a.get("hits") or [], b.get("hits") or [])
        return out

    def _lane_change(
        self, tid: str, np: str, at_bar: int, lane: str, x: dict, y: dict, spp_a: int, spp_b: int
    ) -> list[str]:
        out: list[str] = []
        lane_np = _lane_np(lane)
        lane_in = _lane_in(lane, np)
        if x.get("steps") != y.get("steps"):
            if same(parse_steps(x["steps"]), parse_steps(y["steps"])):
                out.append(
                    f"Rewrote the pattern of {lane_np} in a different notation (sounds the same)"
                )
            else:
                out += _steps_change(lane, tid, at_bar, x["steps"], y["steps"], spp_a, spp_b)
        if x.get("sample") != y.get("sample") or not same(x.get("slice"), y.get("slice")):
            if x.get("sample") and y.get("sample"):
                out.append(
                    f"Changed the sample of {lane_np} from {_base(x['sample'])} to {_base(y['sample'])}"
                )
            else:
                out.append(
                    f"Changed the sound of {lane_np}: was {_lane_sound(x)}, now {_lane_sound(y)}"
                )
        if not same(x.get("pitch_semitones"), y.get("pitch_semitones")):
            d = _f(y.get("pitch_semitones")) - _f(x.get("pitch_semitones"))
            out.append(
                f"Tuned {lane_in} {'up' if d > 0 else 'down'} "
                f"{_semitones(d)} (like a sampler: higher is shorter)"
            )
        if bool(x.get("reverse")) != bool(y.get("reverse")):
            out.append(
                f"Reversed {lane_in} (now plays backwards)"
                if y.get("reverse")
                else f"{_cap(lane_in)} {_v(lane_in, 'plays')} forwards again"
            )
        if x.get("choke") != y.get("choke"):
            out.append(
                f"Took {lane_in} out of choke group {x.get('choke')}"
                if y.get("choke") is None
                else f"Put {lane_in} in choke group {y.get('choke')} "
                "(a hit in the group cuts off the previous one)"
            )
        if not same(x.get("gain_db"), y.get("gain_db")):
            d = _f(y.get("gain_db")) - _f(x.get("gain_db"))
            if x.get("sample") != y.get("sample"):
                out.append(
                    f"Adjusted the configured gain of {lane_np} by {_n(d)} dB; with the sample changed, this does not measure the audible level change"
                )
            else:
                out.append(f"Turned {lane_in} {'up' if d > 0 else 'down'} {_n(abs(d))} dB")
        if not same(x.get("pan"), y.get("pan")):
            out.append(f"Panned {lane_in} ({_n(x.get('pan'))} to {_n(y.get('pan'))})")
        for k in sorted(
            (set(x) | set(y))
            - {"steps", "sample", "gain_db", "pan", "overrides"}
            - {"slice", "pitch_semitones", "reverse", "choke"}
        ):
            if not same(x.get(k), y.get(k)):
                out.append(f"Changed {k} of {lane_in} from {_n(x.get(k))} to {_n(y.get(k))}")
        return out

    def _instrument(self, np: str, a: dict, b: dict) -> list[str]:
        out: list[str] = []
        for k in sorted((set(a) | set(b)) - {"params"}):
            va, vb = a.get(k), b.get(k)
            if same(va, vb):
                continue
            if k == "preset":
                if va is None:
                    out.append(f"Put the preset {_base(vb)} on {np}")
                elif vb is None:
                    out.append(f"Removed the preset from {np} (was {_base(va)})")
                else:
                    out.append(f"Changed the preset of {np} from {_base(va)} to {_base(vb)}")
            elif k == "plugin":
                out.append(f"Changed the instrument of {np} from {va} to {vb}")
            else:
                out.append(f"Changed {k} of the instrument of {np} from {_n(va)} to {_n(vb)}")
        pa, pb = a.get("params") or {}, b.get("params") or {}
        for name in sorted(set(pa) | set(pb)):
            va, vb = pa.get(name), pb.get(name)
            if same(va, vb):
                continue
            if va is None:
                out.append(f"Set '{name}' of the instrument of {np} to {_n(vb)}")
            elif vb is None:
                out.append(f"Removed the '{name}' setting from the instrument of {np}")
            else:
                word = "Raised" if _f(vb) > _f(va) else "Lowered"
                out.append(f"{word} '{name}' of the instrument of {np} ({_n(va)} to {_n(vb)})")
        return out

    def _notes(self, np: str, a: list[dict], b: list[dict]) -> list[str]:
        al = align_items(a, b, NOTES)
        out: list[str] = []
        mods = al.modified(a, b)
        trans: list[float] = []
        other: Counter[str] = Counter()
        bars_touched: list[int] = []
        for ia, ib in mods:
            x, y = a[ia], b[ib]
            diff_keys = {k for k in set(x) | set(y) if not same(x.get(k), y.get(k))}
            bars_touched.append(_bar_of(_f(y["beat"])))
            if diff_keys == {"pitch"}:
                trans.append(_f(y["pitch"]) - _f(x["pitch"]))
            elif diff_keys == {"velocity"}:
                other["velocity"] += 1
            elif diff_keys == {"length_beats"}:
                other["longer" if _f(y["length_beats"]) > _f(x["length_beats"]) else "shorter"] += 1
            elif "beat" in diff_keys:
                other["moved"] += 1
            else:
                other["edited"] += 1
        if trans:
            uniq = set(round(t, 6) for t in trans)
            n = len(trans)
            whole = n == len(a) == len(b) and not al.added and not al.removed
            if len(uniq) == 1:
                d = trans[0]
                word = "up" if d > 0 else "down"
                if whole:
                    out.append(f"Transposed {np} {word} {_semitones(d)}")
                else:
                    out.append(f"Transposed {_count(n, 'note')} of {np} {word} {_semitones(d)}")
            else:
                out.append(f"Transposed {_count(n, 'note')} of {np} (different intervals)")
        for key, text in (
            ("velocity", "Changed the dynamics of {notes} of {np}"),
            ("longer", "Lengthened {notes} of {np}"),
            ("shorter", "Shortened {notes} of {np}"),
            ("moved", "Moved {notes} of {np}"),
            ("edited", "Edited {notes} of {np}"),
        ):
            n = other.get(key, 0)
            if n:
                out.append(text.format(notes=_count(n, "note"), np=np))
        if al.added:
            bars = [_bar_of(_f(b[i]["beat"])) for i in al.added]
            n = len(al.added)
            out.append(f"Added {_count(n, 'note')} to {np} in {_bars_text(min(bars), max(bars))}")
        if al.removed:
            bars = [_bar_of(_f(a[i]["beat"])) for i in al.removed]
            n = len(al.removed)
            out.append(
                f"Removed {_count(n, 'note')} from {np} in {_bars_text(min(bars), max(bars))}"
            )
        return out

    # -- fx -------------------------------------------------------------------------------

    def _fx_chain(self, tid: str | None, a: list[dict], b: list[dict]) -> list[str]:
        out: list[str] = []
        scope = "tracks" if tid is not None else "master"
        owner = _scope_np(tid)
        al = fx_alignment(a, b)
        for ia, ib in al.pairs:
            fa, fb = a[ia], b[ib]
            fxid = fb.get("id")
            if not same(fa, fb):
                out += self._fx_change(tid, owner, fa, fb, b)
            if fxid:
                out += self._auto_sentences(self._targets_for(scope, tid, fxid))
        for ia in al.removed:
            fa = a[ia]
            s = f"Removed {_fx_def(fa, a)} from {owner}"
            if fa.get("id"):
                targets = self._targets_for(scope, tid, fa["id"])
                if any(t in self.a_auto and t not in self.b_auto for t in targets):
                    s += " (and its automation)"
                self.consumed.update(targets)
            out.append(s)
        for ib in al.added:
            fb = b[ib]
            targets = self._targets_for(scope, tid, fb.get("id")) if fb.get("id") else []
            added_autos = [t for t in targets if t in self.b_auto and t not in self.a_auto]
            if added_autos:
                first = added_autos[0]
                xb = self.b_auto[first]
                leaf = first.rsplit(".", 1)[-1]
                ind, _, _ = _fx_kind(fb)
                out.append(
                    f"Added {ind} automated {_auto_values(leaf, xb)} {_bar_span(xb['points'])} "
                    f"on {owner}{_curve_note(xb)}"
                )
                self.consumed.add(first)
                out += self._auto_sentences([t for t in targets if t != first])
            else:
                out.append(f"Added {self._fx_added(fb)} to {owner}")
                out += self._auto_sentences(targets)
        if al.reordered:
            out.append(f"Changed the order of the effects on {owner}")
        return out

    def _fx_added(self, fx: dict) -> str:
        ind, _, _ = _fx_kind(fx)
        t = fx.get("type")
        if t in ("lowpass", "highpass"):
            return f"{ind} at {_hz(fx['cutoff_hz'])}"
        if t == "sidechain":
            key = _track_np(fx["key_track"])
            if fx.get("key_lane"):
                key = f"{_lane_np(fx['key_lane'])} on {key}"
            return f"{ind} keyed to {key} (depth {_n(fx['depth'])})"
        if t == "compressor":
            return f"{ind} ({_n(fx['ratio'])}:1, threshold {_n(fx['threshold_db'])} dB)"
        if t == "limiter":
            return f"{ind} (ceiling {_n(fx['ceiling_db'])} dB)"
        if t == "gain":
            return f"a {_n(fx['gain_db'])} dB gain stage"
        if t == "delay":
            return f"{ind} set to {_note_value(_f(fx['time_beats']))}"
        if t == "saturation":
            return f"{ind} ({_n(fx['drive_db'])} dB of drive)"
        if t == "plugin":
            preset = f" with the preset {_base(fx['preset'])}" if fx.get("preset") else ""
            return f"{ind}{preset}"
        return ind

    def _fx_change(
        self, tid: str | None, owner: str, a: dict, b: dict, chain: list[dict]
    ) -> list[str]:
        out: list[str] = []
        dfn = _fx_def(b, chain)
        if a.get("type") != b.get("type"):
            return [f"Replaced {_fx_def(a, chain)} on {owner} with {_fx_kind(b)[0]}"]
        t = b.get("type")
        for k in sorted((set(a) | set(b)) - {"id", "type", "params"}):
            va, vb = a.get(k), b.get(k)
            if same(va, vb):
                continue
            out.append(self._fx_param(t, k, va, vb, dfn, owner))
        pa, pb = a.get("params") or {}, b.get("params") or {}
        for name in sorted(set(pa) | set(pb)):
            va, vb = pa.get(name), pb.get(name)
            if not same(va, vb):
                out.append(
                    f"Adjusted the '{name}' parameter of {dfn} on {owner} from {_n(va)} to {_n(vb)}"
                )
        return out

    def _fx_param(self, t: str | None, k: str, va: Any, vb: Any, dfn: str, owner: str) -> str:
        up = _f(vb) > _f(va)
        on = f"on {owner}"
        fx = f"{dfn} {on}"  # 'the compressor on the bass'
        rng = f"({_n(va)} to {_n(vb)})"
        ms = f"({_n(va)} to {_n(vb)} ms)"
        if k == "cutoff_hz":
            if t == "lowpass":
                return f"{'Opened' if up else 'Closed'} {fx} from {_hz(va)} to {_hz(vb)}"
            if t == "highpass":
                return f"{'Raised' if up else 'Lowered'} the cutoff of {fx} from {_hz(va)} to {_hz(vb)}"
        if k == "order":
            return f"{_cap(fx)} is now order {_n(vb)} (was {_n(va)})"
        if t == "sidechain":
            if k == "depth":
                return f"{'Deeper' if up else 'Shallower'} sidechain {rng} {on}"
            if k == "key_track":
                return f"The sidechain {on} now responds to {_track_np(str(vb))} (was {_track_np(str(va))})"
            if k == "key_lane":
                if vb is None:
                    return f"The sidechain {on} now responds to the whole track, not a single lane"
                return f"The sidechain {on} now responds only to {_lane_np(str(vb))}"
            if k == "release_ms":
                return f"{'Longer' if up else 'Shorter'} sidechain release {ms} {on}"
            if k == "attack_ms":
                return f"{'Slower' if up else 'Faster'} sidechain attack {ms} {on}"
        if t == "compressor":
            if k == "threshold_db":
                return f"{'Raised' if up else 'Lowered'} the threshold of {fx} from {_n(va)} to {_n(vb)} dB ({'compresses less' if up else 'compresses more'})"
            if k == "ratio":
                return f"{'More' if up else 'Less'} compression {on} ({_n(va)}:1 to {_n(vb)}:1)"
            if k == "makeup_gain_db":
                return f"{'Raised' if up else 'Lowered'} the makeup gain of {fx} by {_n(abs(_f(vb) - _f(va)))} dB"
            if k in ("attack_ms", "release_ms"):
                w = "attack" if k == "attack_ms" else "release"
                return f"{'Slower' if up else 'Faster'} {w} on {fx} {ms}"
            if k == "knee_db":
                return f"{'Softer' if up else 'Harder'} knee on {fx} ({_n(va)} to {_n(vb)} dB)"
        if t == "limiter":
            if k == "ceiling_db":
                return f"{'Raised' if up else 'Lowered'} the ceiling of {fx} to {_n(vb)} dB (was {_n(va)})"
            if k == "release_ms":
                return f"{'Longer' if up else 'Shorter'} release on {fx} {ms}"
        if t == "gain" and k == "gain_db":
            return f"{'Raised' if up else 'Lowered'} the gain {on} by {_n(abs(_f(vb) - _f(va)))} dB ({_n(va)} to {_n(vb)} dB)"
        if t == "saturation" and k == "drive_db":
            return f"{'More' if up else 'Less'} saturation ({_n(va)} to {_n(vb)} dB) {on}"
        if t == "reverb":
            if k == "wet_level":
                return f"{'More' if up else 'Less'} reverb {rng} {on}"
            if k == "dry_level":
                return f"{'More' if up else 'Less'} dry signal in the reverb {on} {rng}"
            if k == "room_size":
                return f"{'Bigger' if up else 'Smaller'} reverb {rng} {on}"
            if k == "damping":
                return f"{'Darker' if up else 'Brighter'} reverb {rng} {on}"
            if k == "width":
                return f"{'Wider' if up else 'Narrower'} reverb {rng} {on}"
        if t == "delay":
            if k == "time_beats":
                return f"The delay {on} is now set to {_note_value(_f(vb))} (was {_note_value(_f(va))})"
            if k == "feedback":
                return f"{'More' if up else 'Fewer'} repeats in the delay {on} {rng}"
            if k == "mix":
                return f"{'More' if up else 'Less'} delay {on} {rng}"
        if t in ("chorus", "phaser"):
            name = "chorus" if t == "chorus" else "phaser"
            if k == "rate_hz":
                return f"{'Faster' if up else 'Slower'} {name} {on} ({_n(va)} to {_n(vb)} Hz)"
            if k == "depth":
                return f"{'Deeper' if up else 'Subtler'} {name} {on} {rng}"
            if k == "mix":
                return f"{'More' if up else 'Less'} {name} {on} {rng}"
        if t == "plugin" and k == "preset":
            if va is None:
                return f"Put the preset {_base(vb)} on {fx}"
            return f"Changed the preset of {fx} from {_base(va)} to {_base(vb)}"
        if t == "plugin" and k == "plugin":
            return f"Changed the plugin {on} from {va} to {vb}"
        noun = _PARAM_NOUNS.get(k, f"'{k}'")
        return f"Changed {noun} of {fx} from {_val(k, va)} to {_val(k, vb)}"

    # -- master ---------------------------------------------------------------------------

    def _master(self) -> list[str]:
        a, b = self.da.get("master") or {}, self.db.get("master") or {}
        out: list[str] = []
        if not same(a.get("gain_db"), b.get("gain_db")):
            d = _f(b.get("gain_db")) - _f(a.get("gain_db"))
            out.append(f"Turned the master {'up' if d > 0 else 'down'} {_n(abs(d))} dB")
        out += self._auto_sentences(
            [t for t in self._targets_for("master", None) if parse_automation_target(t)[2] is None]
        )
        if not same(a.get("target_lufs"), b.get("target_lufs")):
            if b.get("target_lufs") is None:
                out.append("Removed the master's loudness target")
            elif a.get("target_lufs") is None:
                out.append(f"Set a loudness target of {_n(b['target_lufs'])} LUFS on the master")
            else:
                out.append(
                    f"The master's loudness target is now {_n(b['target_lufs'])} LUFS "
                    f"(was {_n(a['target_lufs'])})"
                )
        for k in sorted((set(a) | set(b)) - {"fx", "gain_db", "target_lufs"}):
            if not same(a.get(k), b.get(k)):
                out.append(f"Changed the master's {k} from {_n(a.get(k))} to {_n(b.get(k))}")
        out += self._fx_chain(None, a.get("fx") or [], b.get("fx") or [])
        return out


def describe_song(a: Song, b: Song) -> list[str]:
    """One English sentence per musical change between two songs (no final
    period, capitalised). Empty when the songs are musically identical."""
    return _Describer(a, b).run()


def musical_summary(sentences: list[str], extra: list[str] | None = None) -> str:
    """Join sentences into one paragraph; ``extra`` (e.g. the metrics delta)
    is appended as a last sentence."""
    parts = [s.rstrip(".") for s in sentences]
    if extra:
        parts.append(_cap("; ".join(extra)))
    if not parts:
        return "No musical changes."
    return ". ".join(parts) + "."


# ---------------------------------------------------------------------------
# WP16: per-bar lane overrides, free hits, clip pass overrides
# ---------------------------------------------------------------------------

_ORDINAL_BEAT = {1: "first", 2: "second", 3: "third", 4: "fourth"}


def _beat_pos(pos: float) -> str:
    """'the third beat', "the 'and' of 2" (pos = 0-based beat inside the bar)."""
    beat = int(pos + _EPS) + 1
    frac = round(pos - int(pos + _EPS), 6)
    if abs(frac) < _EPS:
        return f"the {_ORDINAL_BEAT[beat]} beat" if beat in _ORDINAL_BEAT else f"beat {beat}"
    return _step_pos(pos)


def _positions_text(positions: list[float]) -> str:
    whole = [p for p in positions if abs(p - round(p)) < _EPS]
    if len(positions) > 1 and len(whole) == len(positions):
        beats = sorted(int(round(p)) + 1 for p in positions)
        return "beats " + _join([str(b) for b in beats])
    return _join([_beat_pos(p) for p in positions])


def _bar_velocities(pattern: dict, lane: dict, bar: int, at_bar: int) -> list:
    over = (lane.get("overrides") or {}).get(bar, (lane.get("overrides") or {}).get(str(bar)))
    spp = pattern.get("steps_per_bar", 16)
    if over is not None:
        return parse_steps(over)
    vel = parse_steps(lane.get("steps") or "") or [None] * (spp * pattern.get("bars", 1))
    tile = (bar - at_bar) % max(1, pattern.get("bars", 1))
    return vel[tile * spp : (tile + 1) * spp]


def _override_change(
    lane: str, np: str, at_bar: int, pa: dict, pb: dict, x: dict, y: dict
) -> list[str]:
    """Sentences for single-bar exceptions: 'Removed the kick from the third beat of bar 7'."""
    oa = {int(k): v for k, v in (x.get("overrides") or {}).items()}
    ob = {int(k): v for k, v in (y.get("overrides") or {}).items()}
    bars = sorted(b for b in set(oa) | set(ob) if oa.get(b) != ob.get(b))
    if not bars or pa.get("steps_per_bar", 16) != pb.get("steps_per_bar", 16):
        return []
    spp = pb.get("steps_per_bar", 16)
    lane_np = _lane_in(lane, np)
    groups: dict[tuple, list[int]] = {}
    for bar in bars:
        va = _bar_velocities(pa, x, bar, at_bar)
        vb = _bar_velocities(pb, y, bar, at_bar)
        rem = tuple(
            i * BEATS_PER_BAR / spp
            for i, (u, v) in enumerate(zip(va, vb, strict=False))
            if u is not None and v is None
        )
        add = tuple(
            i * BEATS_PER_BAR / spp
            for i, (u, v) in enumerate(zip(va, vb, strict=False))
            if u is None and v is not None
        )
        loud = tuple(
            i * BEATS_PER_BAR / spp
            for i, (u, v) in enumerate(zip(va, vb, strict=False))
            if u is not None and v is not None and v > u + _EPS
        )
        soft = tuple(
            i * BEATS_PER_BAR / spp
            for i, (u, v) in enumerate(zip(va, vb, strict=False))
            if u is not None and v is not None and v < u - _EPS
        )
        if rem or add or loud or soft:
            groups.setdefault((rem, add, loud, soft), []).append(bar)
    if len(groups) > 4:
        return [f"Hand-edited {lane_np} in {_bar_list(bars)}"]
    out: list[str] = []
    for (rem, add, loud, soft), where_bars in groups.items():
        where = _bar_list(where_bars)
        acts: list[str] = []
        if rem:
            hit = "the hit" if len(rem) == 1 else "the hits"
            acts.append(f"removed {hit} on {_positions_text(list(rem))}")
        if add:
            acts.append(
                ("added a hit on " if len(add) == 1 else "added hits on ")
                + _positions_text(list(add))
            )
        if loud:
            acts.append("harder hits on " + _positions_text(list(loud)))
        if soft:
            acts.append("softer hits on " + _positions_text(list(soft)))
        if rem and not (add or loud or soft):
            out.append(f"Removed {lane_np} from {_positions_text(list(rem))} of {where}")
        else:
            out.append(f"In {where}, {lane_np}: {'; '.join(acts)}")
    return out


def _lane_sound(lane: dict) -> str:
    """'sample kick-01' / 'a slice of chop c1 (from beat 3, 1 beat)' (WP17)."""
    sl = lane.get("slice")
    if not sl:
        return f"sample {_base(lane.get('sample'))}"
    length = _f(sl.get("length_beats"))
    span = _count(length, "beat")
    start = _f(sl.get("start_beats"))
    speed = " at the source's speed" if sl.get("speed") == "source" else ""
    if sl.get("chop"):
        return f"a slice of chop {sl['chop']} (from beat {_n(start + 1)}, {span}){speed}"
    where = f"bar {sl.get('start_downbeat')}" + (f" + {_count(start, 'beat')}" if start else "")
    return f"a slice of source {sl.get('source')} ({where}, {span}){speed}"


def _hit_key(h: dict) -> tuple:
    return (h.get("lane"), round(_f(h.get("beat")), 6))


def _free_hits_change(np: str, a: list[dict], b: list[dict]) -> list[str]:
    """Free-timed hits (pattern.hits): grouped by lane, with their bars."""
    from .diff import HITS

    al = align_items(a, b, HITS)
    out: list[str] = []
    by: dict[tuple[str, str], list[int]] = {}
    for i in al.added:
        by.setdefault(("add", b[i]["lane"]), []).append(_bar_of(_f(b[i]["beat"])))
    for i in al.removed:
        by.setdefault(("rem", a[i]["lane"]), []).append(_bar_of(_f(a[i]["beat"])))
    for ia, ib in al.modified(a, b):
        x, y = a[ia], b[ib]
        kind = (
            "moved"
            if not same(x.get("beat"), y.get("beat"))
            else "gate"
            if not same(x.get("length_beats"), y.get("length_beats"))
            else "edit"
        )
        by.setdefault((kind, y["lane"]), []).append(_bar_of(_f(y["beat"])))
    for (kind, lane), bars in by.items():
        hits = _count(len(bars), "free hit")
        where = _bars_text(min(bars), max(bars))
        lane_np = _lane_in(lane, np)
        if kind == "add":
            out.append(f"Added {hits} of {lane_np} in {where}")
        elif kind == "rem":
            out.append(f"Removed {hits} of {lane_np} in {where}")
        elif kind == "moved":
            out.append(f"Moved {hits} of {lane_np} in {where}")
        elif kind == "gate":
            out.append(f"Changed the length of {hits} of {lane_np} in {where}")
        else:
            out.append(f"Changed the dynamics of {hits} of {lane_np} in {where}")
    return out


_CLIP_WP16 = {
    "instances",
    "trim_start_beats",
    "stretch",
    "gain_db",
    "reverse",
    "fade_in_ms",
    "fade_out_ms",
}


def _clip_wp16(k: str, va: Any, vb: Any, what: str, np: str) -> list[str]:
    clip = f"the clip of {what} on {np}"
    if k == "gain_db":
        d = _f(vb) - _f(va)
        return [f"Turned {clip} {'up' if d > 0 else 'down'} {_n(abs(d))} dB"]
    if k == "reverse":
        return [
            f"Reversed {clip} (now plays backwards)" if vb else f"{_cap(clip)} plays forwards again"
        ]
    if k == "stretch":
        return [
            f"Stretched {clip} ×{_n(vb)} without changing its pitch (was ×{_n(va if va is not None else 1)})"
        ]
    if k == "trim_start_beats":
        d = _f(vb) - _f(va)
        word = "further in" if d > 0 else "earlier"
        return [f"Trimmed the start of {clip}: it starts {_beats(abs(d))} {word} in the material"]
    if k in ("fade_in_ms", "fade_out_ms"):
        kind = "fade-in" if k == "fade_in_ms" else "fade-out"
        if vb is None:
            return [f"Removed the {kind} from {clip}"]
        return [f"Put a {_n(vb)} ms {kind} on {clip}"]
    # instances: per pass
    ia = {int(x): v for x, v in (va or {}).items()}
    ib = {int(x): v for x, v in (vb or {}).items()}
    out: list[str] = []
    for n in sorted(set(ia) | set(ib)):
        x, y = ia.get(n) or {}, ib.get(n) or {}
        rep = f"repeat {n} of {clip}"
        if bool(x.get("mute")) != bool(y.get("mute")):
            out.append(f"{'Muted' if y.get('mute') else 'Unmuted'} {rep}")
        if not same(_f(x.get("gain_db")), _f(y.get("gain_db"))):
            d = _f(y.get("gain_db")) - _f(x.get("gain_db"))
            out.append(f"Turned {rep} {'up' if d > 0 else 'down'} {_n(abs(d))} dB")
        if not same(_f(x.get("pitch_semitones")), _f(y.get("pitch_semitones"))):
            d = _f(y.get("pitch_semitones")) - _f(x.get("pitch_semitones"))
            out.append(f"Pitched {rep} {'up' if d > 0 else 'down'} {_semitones(d)}")
        if bool(x.get("reverse")) != bool(y.get("reverse")):
            out.append(
                f"Reversed {rep}" if y.get("reverse") else f"{_cap(rep)} plays forwards again"
            )
    return out
