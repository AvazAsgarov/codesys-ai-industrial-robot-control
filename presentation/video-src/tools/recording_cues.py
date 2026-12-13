"""Read the edit's cues from a soft-PLC trajectory recording and write them into the compositions.

Run from presentation/video-src:  python -I tools/recording_cues.py

shots.json gives, per composition, "cues": {"recording": <name in presentation/tools/twin/recordings>,
"blocks": [[comp_start, comp_end, rec_offset], ...]} (recording time = composition time + rec_offset).
From the recording's .jsonl it takes, inside each block:
- steps: GVL_Bridge.ePickStep changes as [t, name]. Values shorter than SKIP s are left out (StartTracking lasts one
  20 ms cycle before Approach), except Grip; every shown value stays at least MIN_HOLD s (a later change waits);
- vacuum: GVL_Bridge.xVacuumOk changes as [t, bool];
- bins: bin count changes as [t, bin index, before, after] (the twin's counters, which the PLC's
  fbCell.aBins[i].uiCount follow);
and writes {"steps", "vacuum", "bins", "start"} (start = values at each block start) into
compositions/<name>.html between the CUES markers, and into cues/<name>.json.
"""

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
RECORDINGS = HERE.parent / "tools" / "twin" / "recordings"
STEPS = ["Idle", "MoveHome", "MoveReady", "WaitPart", "StartTracking", "Approach", "Descend", "Grip", "Lift",
         "MoveToBin", "Release", "Retract", "Aborting", "Aborted", "Error", "RecoverLift"]
MIN_HOLD = 0.35
SKIP = 0.1
KEEP = {"Grip"}


def scan(recording: str, blocks: list) -> dict:
    lo = min(b[0] + b[2] for b in blocks) - 0.5
    hi = max(b[1] + b[2] for b in blocks) + 0.5
    rows = []
    with open(RECORDINGS / f"{recording}.jsonl", encoding="utf-8") as f:
        for line in f:
            t = float(line[line.index('"t":') + 4:line.index(",", line.index('"t":'))])
            if t < lo:
                continue
            if t > hi:
                break
            s = json.loads(line)
            rows.append((t, s["plc"]["diag"]["pick_step"], s["twin"]["vacuum_ok"], s["twin"]["bin_counts"]))
    out = {"steps": [], "raw": [], "vacuum": [], "bins": [], "start": []}
    for c0, c1, off in blocks:
        blk = [r for r in rows if c0 + off <= r[0] < c1 + off]
        if not blk:
            continue
        first = blk[0]
        out["start"].append({"t": c0, "step": STEPS[first[1]], "vacuum": first[2], "bins": first[3]})
        raw, prev = [(c0, STEPS[first[1]])], first
        for r in blk[1:]:
            t = round(r[0] - off, 3)
            if r[1] != prev[1]:
                raw.append((t, STEPS[r[1]]))
            if r[2] != prev[2]:
                out["vacuum"].append([t, r[2]])
            for i, (a, b) in enumerate(zip(prev[3], r[3])):
                if a != b:
                    out["bins"].append([t, i, a, b])
            prev = r
        out["raw"] += [[t, n] for t, n in raw]
        ends = [x[0] for x in raw[1:]] + [c1]
        kept = [x for x, e in zip(raw, ends) if e - x[0] >= SKIP or x[1] in KEEP or x is raw[0]]
        shown_at = None
        for t, n in kept:
            if out["steps"] and out["steps"][-1][1] == n and out["steps"][-1][0] >= c0:
                continue
            at = t if shown_at is None else max(t, shown_at + MIN_HOLD)
            out["steps"].append([round(at, 3), n])
            shown_at = at
    return out


def main() -> None:
    cfg = json.loads((HERE / "shots.json").read_text(encoding="utf-8"))
    (HERE / "cues").mkdir(exist_ok=True)
    for name, comp in cfg["compositions"].items():
        c = comp.get("cues")
        if not c:
            continue
        cues = scan(c["recording"], c["blocks"])
        (HERE / "cues" / f"{name}.json").write_text(json.dumps(cues, indent=1), encoding="utf-8")
        f = HERE / "compositions" / f"{name}.html"
        txt = f.read_text(encoding="utf-8")
        block = ("/* CUES:BEGIN (written by tools/recording_cues.py from " + c["recording"] + ") */\n      const CUES = "
                 + json.dumps(cues, separators=(",", ":")) + ";\n      /* CUES:END */")
        new = re.sub(r"/\* CUES:BEGIN.*?/\* CUES:END \*/", lambda _: block, txt, flags=re.S)
        if new != txt:
            f.write_text(new, encoding="utf-8")
        if name == "defect-sorting" and c.get("timing_json"):  # slide 08: target bin and bin counters from the video
            names = ["TypeA", "TypeB", "TypeC", "Rework", "Scrap", "Quarantine"]
            blocks = c["blocks"]
            timing = {
                "video": f"assets/video/{name}.mp4", "duration_s": comp["duration"],
                "eTargetBin": [[b[0], comp.get("target_bins", ["Rework", "Scrap"])[i]] for i, b in enumerate(blocks)],
                "bin_counts_at": [{"t": s["t"], "counts": dict(zip(names, s["bins"]))} for s in cues["start"]],
                "bin_changes": [{"t": tt, "bin": names[i], "index": i, "from": a, "to": b} for tt, i, a, b in cues["bins"]],
                "source": f"{c['recording']}: twin bin counters (PRG_Main.fbCell.aBins[i].uiCount follows them), "
                          f"video = recording - " + ", ".join(f"{b[2]} ({b[0]:g}-{b[1]:g} s)" for b in blocks),
            }
            (HERE.parent / "assets" / "video" / c["timing_json"]).write_text(json.dumps(timing, indent=2), encoding="utf-8")
        elif c.get("timing_json"):  # the slide's step list: data-at per ePickStep, straight from the log
            first = {}
            for tt, n in cues["raw"]:
                if n not in first and tt >= 0:
                    first[n] = tt
            order = ["WaitPart", "StartTracking", "Approach", "Descend", "Grip", "Lift", "MoveToBin", "Release"]
            first.setdefault("StartTracking", first.get("Approach"))  # one 20 ms cycle, no sample of its own
            timing = {
                "video": f"assets/video/{name}.mp4", "duration_s": comp["duration"], "data_cycle": comp["duration"],
                "steps": [{"enum": n, "data_at": round(first[n], 2)} for n in order if n in first],
                "after_release": [{"enum": n, "at": round(tt, 2)} for n in ("Retract", "MoveReady")
                                  for tt in [next((x for x, m in cues["raw"] if m == n and x > first.get("Release", 1e9)), None)]
                                  if tt is not None],
                "source": f"{c['recording']} plc.diag.pick_step, video = recording - {c['blocks'][0][2]}",
            }
            (HERE.parent / "assets" / "video" / c["timing_json"]).write_text(json.dumps(timing, indent=2), encoding="utf-8")
        print(name, len(cues["steps"]), "steps,", len(cues["vacuum"]), "vacuum,", len(cues["bins"]), "bin changes")


if __name__ == "__main__":
    main()
