"""Summary of a recording: per part its class, quality, capture, grip, release, bin and THX-02's
verdict; the PLC states and the run report. Picks the candidates for the deck compositions.

Usage: ``python tools/uv_run.py python inspect_recording.py <recording without extension>``
"""

import json
import sys
from pathlib import Path

CLS = {0: "box", 1: "jar", 2: "can"}
QUAL = {0: "unknown", 1: "ok", 2: "rework", 3: "scrap"}
BINS = ("TypeA", "TypeB", "TypeC", "Rework", "Scrap", "Quarantine")
EXPECTED = {("ok", 0): 0, ("ok", 1): 1, ("ok", 2): 2}


def main(path: Path) -> None:
    lines = [json.loads(x) for x in path.with_suffix(".jsonl").read_text(encoding="utf-8").splitlines()]
    meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    rep = meta.get("report") or {}
    decisions = {int(d["part_id"]): d for d in rep.get("decisions", [])}
    parts: dict[int, dict] = {}
    prev_seq, prev_state = None, None
    states = []
    for ln in lines:
        t = ln["t"]
        st = ln["plc"]["state"]
        if st != prev_state:
            states.append((round(t, 2), st, ln["plc"]["diag"]["newest_alarm"]))
            prev_state = st
        cap = ln["plc"]["capture"]
        if cap["seq"] not in (0, prev_seq):
            near = [p for p in ln["parts"] if p["on_belt"]]
            if near:
                p = min(near, key=lambda q: abs(q["x_mm"] - 300.0))
                parts.setdefault(p["pid"], {})["plc_id"] = cap["part_id"]
                parts[p["pid"]]["capture_t"] = t
        prev_seq = cap["seq"]
        for p in ln["parts"]:
            d = parts.setdefault(p["pid"], {})
            d.setdefault("cls", p["cls"])
            d.setdefault("quality", p["quality"])
            d.setdefault("first_t", t)
            if p["held"] and "grip_t" not in d:
                d["grip_t"] = t
            if "grip_t" in d and not p["held"] and "release_t" not in d:
                d["release_t"] = t
            if p["in_bin"] is not None:
                d["bin"] = p["in_bin"]
    print(f"{path.name}: {len(lines)} samples, {lines[-1]['t']:.1f} s; states (t, state, newest alarm): {states}")
    print(" pid plc  part        cap_t  grip_t  rel_t   bin         thx02     ok?")
    for pid in sorted(parts):
        d = parts[pid]
        dec = decisions.get(d.get("plc_id", -1))
        verdict = QUAL.get(int(dec["quality"]), "?") + ("/AI" if dec and int(dec.get("source", 0)) == 1 else "/rule") if dec else "-"
        want = {"rework": 3, "scrap": 4}.get(d["quality"], d["cls"])
        b = d.get("bin")
        print(f" {pid:3d} {d.get('plc_id', '-')!s:>4} {CLS[d['cls']]}/{d['quality']:<7} "
              f"{d.get('capture_t', float('nan')):6.1f} {d.get('grip_t', float('nan')):7.1f} "
              f"{d.get('release_t', float('nan')):6.1f}  {BINS[b] if b is not None else '-':<11} {verdict:<9} "
              f"{'yes' if b == want else ('-' if b is None else 'NO')}")
    keys = ("spawned", "captures", "bin_counts", "wrong_bin", "missed", "lost", "overruns", "max_gap_ms",
            "decisions_written", "decisions_dropped")
    print("report:", {k: rep.get(k) for k in keys})


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
