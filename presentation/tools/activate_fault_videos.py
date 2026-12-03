"""Switch slide 18's fault videos on once their files exist.

Usage (from presentation/): python -I tools/activate_fault_videos.py
For every fault-scenario-<fault>.mp4 that exists in assets/video/, drop the video's
data-s18-pending flag and point its poster at the video's own frame-0 jpg (if present),
so the slide shows no jump when the video starts. Safe to run again.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLIDE = ROOT / "src" / "slides" / "18-scenarios.html"
VIDEO = ROOT / "assets" / "video"


def main() -> None:
    """Activate each delivered fault video in slide 18."""
    html = SLIDE.read_text(encoding="utf-8")
    for fault in ("estop", "door", "bridge", "binfull"):
        mp4 = VIDEO / f"fault-scenario-{fault}.mp4"
        if not mp4.is_file():
            print(f"{fault}: not rendered yet")
            continue
        pat = re.compile(
            rf'(<video[^>]*data-src="assets/video/fault-scenario-{fault}\.mp4"[^>]*>)', re.S
        )
        m = pat.search(html)
        if not m:
            raise SystemExit(f"{fault}: video element not found in slide 18")
        tag = m.group(1).replace(" data-s18-pending", "")
        if (VIDEO / f"fault-scenario-{fault}.jpg").is_file():
            tag = re.sub(r'poster="[^"]*"', f'poster="assets/video/fault-scenario-{fault}.jpg"', tag)
        html = html[: m.start(1)] + tag + html[m.end(1) :]
        print(f"{fault}: active")
    SLIDE.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    main()
