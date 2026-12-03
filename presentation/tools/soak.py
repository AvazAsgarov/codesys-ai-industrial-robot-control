"""Soak test: run the deck for a long time and watch for crashes, errors and leaks (headless Chrome, GPU).

Usage:
    python -I tools/soak.py                          3 min on each looping slide, then 15 min auto-advance
    python -I tools/soak.py --dwell 01,04 --dwell-s 60 --advance-min 5 --gap 2.2

Phase 1 stays on each --dwell slide for --dwell-s seconds (its loops, chips and videos keep running).
Phase 2 presses ArrowRight every --gap seconds through every slide and step, Home at the end, for
--advance-min minutes. Every --sample-s seconds it forces a garbage collection and records the JS heap,
DOM nodes and event listeners (CDP), the renderer / GPU process memory (psutil, if installed) and what
the engine might leave behind (confetti canvases, chip flashes, running animations, loaded videos).
It prints one line per sample and a summary; renderer crashes, page errors and console errors are
counted. Exit code 1 on a crash or on page errors.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")

PROBE = """(() => ({
  hash: location.hash,
  canvases: document.querySelectorAll('.deck-confetti').length,
  flashes: document.querySelectorAll('.chip__flash').length,
  outs: document.querySelectorAll('.chip__val .is-out').length,
  anims: document.getAnimations().length,
  running: document.getAnimations().filter((a) => a.playState === 'running').length,
  videos: [...document.querySelectorAll('video')].filter((v) => v.getAttribute('src')).length,
  playing: [...document.querySelectorAll('video')].filter((v) => !v.paused).length,
  shown: [...document.querySelectorAll('.slide')].filter((s) => getComputedStyle(s).visibility === 'visible').length,
}))()"""


def proc_mem() -> dict[str, float]:
    """Resident MB of this run's renderer and GPU processes (empty without psutil)."""
    try:
        import psutil  # noqa: PLC0415
    except ImportError:
        return {}
    out: dict[str, float] = {}
    for c in psutil.Process().children(recursive=True):
        try:
            cmd = " ".join(c.cmdline())
            kind = "gpu" if "--type=gpu" in cmd else ("renderer" if "--type=renderer" in cmd else "")
            if kind:
                out[kind] = max(out.get(kind, 0.0), c.memory_info().rss / 1e6)
        except psutil.Error:
            pass
    return out


def main(argv: list[str]) -> int:  # noqa: PLR0915 - one linear script
    """Command line entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--html", default="index.html")
    ap.add_argument("--dwell", default="01,04,07,09,16", help="slides to stay on (comma list, '' for none)")
    ap.add_argument("--dwell-s", type=float, default=180)
    ap.add_argument("--advance-min", type=float, default=15)
    ap.add_argument("--gap", type=float, default=2.2, help="seconds between presses in phase 2")
    ap.add_argument("--sample-s", type=float, default=30)
    ap.add_argument("--json", help="write every sample here")
    args = ap.parse_args(argv)

    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    html = (ROOT / args.html).resolve()
    errors: Counter[str] = Counter()
    crashes: list[str] = []
    samples: list[dict] = []
    t_start = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=str(CHROME) if CHROME.is_file() else None,
            args=["--allow-file-access-from-files", "--autoplay-policy=no-user-gesture-required",
                  "--enable-precise-memory-info"],
        )
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.on("pageerror", lambda e: errors.update([f"pageerror: {str(e)[:160]}"]))
        page.on("console", lambda m: m.type == "error" and "ERR_FILE_NOT_FOUND" not in m.text
                and errors.update([f"console: {m.text[:160]}"]))
        page.on("crash", lambda _: crashes.append(f"{time.time() - t_start:.0f} s"))
        cdp = page.context.new_cdp_session(page)
        cdp.send("Performance.enable")
        page.goto(html.as_uri() + "#01")
        page.wait_for_function("document.documentElement.dataset.deck === 'ready'", timeout=30000)

        def sample(phase: str) -> dict:
            cdp.send("HeapProfiler.collectGarbage")
            met = {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}
            s = {"t": round(time.time() - t_start), "phase": phase, **page.evaluate(PROBE),
                 "heapMB": round(met.get("JSHeapUsedSize", 0) / 1e6, 1), "nodes": int(met.get("Nodes", 0)),
                 "listeners": int(met.get("JSEventListeners", 0)), **{k + "MB": round(v) for k, v in proc_mem().items()}}
            samples.append(s)
            print(" ".join(f"{k}={v}" for k, v in s.items()), flush=True)
            return s

        def wait(seconds: float, phase: str) -> None:
            end = time.time() + seconds
            nxt = time.time() + args.sample_s
            while time.time() < end and not crashes:
                page.wait_for_timeout(min(1000, max(50, (end - time.time()) * 1000)))
                if time.time() >= nxt:
                    sample(phase)
                    nxt += args.sample_s

        try:
            page.wait_for_timeout(15000)                    # the warm-up walk runs first
            sample("start")
            for n in [x.strip() for x in args.dwell.split(",") if x.strip()]:
                page.evaluate(f"Deck.go({int(n)})")
                wait(args.dwell_s, f"dwell-{n}")
                if crashes:
                    break
            page.evaluate("Deck.go(1)")
            page.wait_for_timeout(3000)
            sample("advance-start")
            end = time.time() + args.advance_min * 60
            nxt = time.time() + args.sample_s
            passes = 0
            while time.time() < end and not crashes:
                before = page.evaluate("location.hash")
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(args.gap * 1000)
                if page.evaluate("location.hash") == before:   # the last step: start over
                    passes += 1
                    page.keyboard.press("Home")
                    page.wait_for_timeout(args.gap * 1000)
                    sample(f"pass-{passes}")
                if time.time() >= nxt:
                    sample("advance")
                    nxt += args.sample_s
            page.evaluate("Deck.go(1)")
            page.wait_for_timeout(4000)
            sample("end")
        except Exception as err:  # noqa: BLE001 - a crash ends the walk; report what we have
            errors.update([f"soak stopped: {str(err).splitlines()[0][:160]}"])
        browser.close()

    dur = (time.time() - t_start) / 60
    first = next((s for s in samples if s["phase"] == "start"), samples[0] if samples else {})
    last = samples[-1] if samples else {}
    print(f"\nsoak: {dur:.1f} min, crashes: {len(crashes)} {crashes}")
    for key in ("heapMB", "nodes", "listeners", "rendererMB", "gpuMB"):
        vals = [s[key] for s in samples if key in s]
        if vals:
            print(f"  {key}: start {first.get(key)}  end {last.get(key)}  max {max(vals)}")
    leftovers = {k: max((s[k] for s in samples), default=0) for k in ("canvases", "flashes", "outs", "shown")}
    print(f"  max leftovers: {leftovers}")
    for e, n in errors.most_common(12):
        print(f"  {n}x {e}")
    if args.json:
        Path(args.json).write_text(json.dumps({"samples": samples, "errors": errors, "crashes": crashes}, indent=1))
    return 1 if crashes or any(e.startswith("pageerror") for e in errors) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
