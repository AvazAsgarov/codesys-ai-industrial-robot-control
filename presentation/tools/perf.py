"""Measure frame times while walking the deck (headless Chrome via Python Playwright).

Usage:
    python -I tools/perf.py                     every step forward, then every step back
    python -I tools/perf.py --slides            slide changes only: Shift+Right to the end, then Left back
    python -I tools/perf.py --passes 2          walk twice; the report shows each pass (pass 2 = warm)
    python -I tools/perf.py --gap 150           press faster than the transitions (mid-transition presses)
    python -I tools/perf.py --html _slide-05.html --json out.json

A rAF probe records every frame; each key press opens a --window ms window (the slide transition plus
the entrance). For every press the report lists the frames over 33 ms (duration@ms after the press) and
the long-animation-frame entry that holds them (main-thread style/layout and render time, the script
that blocked). After every settled press it checks the deck state (no double advance, no dead key).

The browser profile is kept between runs (--profile, default in the temp folder), so the GPU shader
cache is warm, as in a browser where the talk was rehearsed. Pass --profile "" for a cold profile.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
PROFILE = Path(tempfile.gettempdir()) / "deck-perf-profile"
LONG_MS = 33.4

PROBE = """
(() => {
  const fp = window.__fp = { frames: [], marks: [], loaf: [] };
  const tick = (t) => { fp.frames.push(t); requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  addEventListener('keydown', (e) => { if (e.key !== 'Shift') fp.marks.push({ t: performance.now(),
      key: e.key, shift: e.shiftKey, from: Deck.slide + '.' + Deck.step }); }, true);
  try {
    new PerformanceObserver((list) => list.getEntries().forEach((e) => fp.loaf.push({
      t: e.startTime, dur: e.duration,
      render: e.renderStart ? e.startTime + e.duration - e.renderStart : 0,
      style: e.styleAndLayoutStart ? e.startTime + e.duration - e.styleAndLayoutStart : 0,
      scripts: (e.scripts || []).map((s) => ({ fn: s.sourceFunctionName, inv: s.invoker,
          dur: Math.round(s.duration) })) })))
      .observe({ type: 'long-animation-frame', buffered: false });
  } catch (err) { /* older Chrome */ }
})();
"""


def tag(n: str, k: int) -> str:
    """The location hash of a state, without the #."""
    return f"{n}.{k}" if k else n


def walk_plan(slides: list[dict], *, slides_only: bool) -> list[tuple[str, str, str]]:
    """[(key, expected hash, js to run first unmeasured)]: forward to the end, then back to the start."""
    if slides_only:
        plan = [("Shift+ArrowRight", s["id"], "") for s in slides[1:]]
        for a, b in zip(reversed(slides[:-1]), reversed(slides[1:])):
            # from step 0 of b, Left lands on a's last step (the real backward entry)
            plan.append(("ArrowLeft", tag(a["id"], a["steps"]), f"Deck.go({int(b['id'])}, 0)"))
        return plan
    states = [tag(s["id"], k) for s in slides for k in range(s["steps"] + 1)]
    return [("ArrowRight", t, "") for t in states[1:]] + [
        ("ArrowLeft", t, "") for t in reversed(states[:-1])
    ]


def frames_in(frames: list[float], t0: float, t1: float) -> list[tuple[float, float]]:
    """(duration, end offset from t0) of the frames that end inside (t0, t1]."""
    return [(b - a, b - t0) for a, b in zip(frames, frames[1:]) if t0 < b <= t1]


def run(args: argparse.Namespace) -> dict:
    """Walk the deck in one browser and return the raw probe data."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    html = (ROOT / args.html).resolve()
    flags = ["--allow-file-access-from-files", "--autoplay-policy=no-user-gesture-required"]
    exe = str(CHROME) if CHROME.is_file() else None
    view = {"viewport": {"width": 1920, "height": 1080}, "device_scale_factor": 1}
    out: dict = {"errors": [], "wrong": [], "plan": []}
    with sync_playwright() as p:
        ctx = None
        if args.profile:
            try:
                ctx = p.chromium.launch_persistent_context(
                    args.profile, executable_path=exe, args=flags, headless=True, **view
                )
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
            except Exception as err:  # noqa: BLE001 - a profile left locked by a killed run
                out["errors"].append(f"profile {args.profile} unusable ({type(err).__name__}); cold run")
                ctx = None
        if ctx is None:
            ctx = p.chromium.launch(executable_path=exe, args=flags)
            page = ctx.new_page(**view)
        page.on("pageerror", lambda e: out["errors"].append(str(e)))
        page.on("crash", lambda _: out["errors"].append("RENDERER CRASHED"))
        page.goto(html.as_uri() + "#01")
        page.wait_for_function("document.documentElement.dataset.deck === 'ready'", timeout=20000)
        if args.js:
            page.evaluate(args.js)
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(1500)
        page.add_script_tag(content=PROBE)
        page.wait_for_timeout(300)
        plan = walk_plan(page.evaluate("Deck.slides"), slides_only=args.slides) * args.passes
        out["plan"] = plan
        try:
            for key, want, pre in plan:
                if pre:
                    page.evaluate(pre)
                    page.wait_for_timeout(600)
                page.keyboard.press(key)
                page.wait_for_timeout(args.gap)
                got = page.evaluate("location.hash").lstrip("#")
                if args.gap >= 300 and got != want:  # noqa: PLR2004 - only once a press has settled
                    out["wrong"].append(f"{key} -> #{got}, expected #{want}")
            page.wait_for_timeout(args.window)
            out["final"] = page.evaluate("location.hash").lstrip("#")
            out["data"] = page.evaluate("window.__fp")
        except Exception as err:  # noqa: BLE001 - a crashed page still reports what it has
            out["errors"].append(f"walk stopped: {err}".splitlines()[0])
            out.setdefault("data", {"frames": [], "marks": [], "loaf": []})
        ctx.close()
    return out


def main(argv: list[str]) -> int:
    """Command line entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--html", default="index.html")
    ap.add_argument("--slides", action="store_true", help="slide changes only, no steps")
    ap.add_argument("--gap", type=int, default=1200, help="ms between key presses")
    ap.add_argument("--window", type=int, default=1100, help="ms measured after each press")
    ap.add_argument("--passes", type=int, default=1, help="walk the deck this many times")
    ap.add_argument("--profile", default=str(PROFILE), help='browser profile kept between runs ("": cold)')
    ap.add_argument("--js", default="", help="script run once the deck is ready, e.g. a Deck.config change")
    ap.add_argument("--top", type=int, default=12, help="slowest presses listed")
    ap.add_argument("--json", help="write the per-press numbers here")
    args = ap.parse_args(argv)

    res = run(args)
    data = res["data"]
    frames, marks = data["frames"], data["marks"]
    per_pass = max(1, len(res["plan"]) // args.passes)
    rows = []
    for i, mk in enumerate(marks):
        t1 = min(marks[i + 1]["t"] if i + 1 < len(marks) else 1e12, mk["t"] + args.window)
        win = frames_in(frames, mk["t"], t1)
        loafs = [lf for lf in data["loaf"] if mk["t"] - 20 <= lf["t"] <= t1]
        rows.append({
            "press": ("Shift+" if mk["shift"] else "") + f"{mk['key']} from {mk['from']}",
            "pass": i // per_pass + 1,
            "max": max((d for d, _ in win), default=0.0),
            "long": [f"{d:.0f}@{at:.0f}" for d, at in win if d > LONG_MS],
            "excess": sum(d - 16.7 for d, _ in win if d > LONG_MS),
            "loaf": max(loafs, key=lambda x: x["dur"]) if loafs else None,
        })
    print(f"{args.html}: final #{res.get('final', '?')}")
    for n in range(1, args.passes + 1):
        rs = [r for r in rows if r["pass"] == n]
        if not rs:
            continue
        long_frames = sum(len(r["long"]) for r in rs)
        print(f"pass {n}: {len(rs)} presses, {long_frames} frames > 33 ms in "
              f"{sum(1 for r in rs if r['long'])} presses (lost {sum(r['excess'] for r in rs):.0f} ms), "
              f"worst {max(r['max'] for r in rs):.0f} ms, "
              f"median worst-per-press {sorted(r['max'] for r in rs)[len(rs) // 2]:.1f} ms")
    for r in sorted(rows, key=lambda r: -r["max"])[: args.top]:
        lf = r["loaf"]
        blame = ""
        if lf:
            sc = max(lf["scripts"], key=lambda s: s["dur"], default=None)
            blame = f"  LoAF {lf['dur']:.0f} (style+layout {lf['style']:.0f}, render {lf['render']:.0f})"
            blame += f" script {sc['dur']} ms {sc['inv']}" if sc and sc["dur"] > 4 else ""  # noqa: PLR2004
        print(f"  {r['max']:6.1f} ms  p{r['pass']} {r['press']:30s} {' '.join(r['long']):18s}{blame}")
    for w in res["wrong"]:
        print(f"  WRONG STATE: {w}")
    for e in res["errors"]:
        print(f"  error: {e}")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": rows, "wrong": res["wrong"]}, indent=1))
    return 1 if res["wrong"] or res["errors"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
