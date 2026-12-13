"""Copy the SoftMotion video's step times into slide 07 (data-cycle, data-at).

Usage (from presentation/): python -I tools/sync_timing.py
Reads assets/video/softmotion.timing.json (written by the video edit) and rewrites the
step list in src/slides/07-softmotion.html. Run it after every re-render of softmotion.mp4.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMING = ROOT / "assets" / "video" / "softmotion.timing.json"
SLIDE = ROOT / "src" / "slides" / "07-softmotion.html"


def main() -> None:
    """Rewrite data-cycle and each step's data-at from the timing file."""
    timing = json.loads(TIMING.read_text(encoding="utf-8"))
    html = SLIDE.read_text(encoding="utf-8")
    html, n = re.subn(
        r'(class="s07-steps" data-cycle=")[^"]*(")', rf"\g<1>{timing['data_cycle']:g}\2", html
    )
    if n != 1:
        raise SystemExit("step list with data-cycle not found in slide 07")
    for step in timing["steps"]:
        pat = rf'data-at="[^"]*"( data-enum="{step["enum"]}")'
        html, n = re.subn(pat, rf'data-at="{step["data_at"]:g}"\1', html)
        if n != 1:
            raise SystemExit(f"step {step['enum']} not found in slide 07")
    SLIDE.write_text(html, encoding="utf-8")
    print(f"slide 07: cycle {timing['data_cycle']:g} s, {len(timing['steps'])} steps synced")


if __name__ == "__main__":
    main()
