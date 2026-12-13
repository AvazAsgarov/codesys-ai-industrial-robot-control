"""Render deck videos from the reel and encode them for the deck.

Run from presentation/video-src:  python -I tools/deliver.py <name> [<name> ...] [--draft]
Names: full-run, softmotion, camera-eye, fault-scenario, defect-sorting.

For each name: the reel's range is rendered by HyperFrames (renders/<name>_master.mp4), then encoded to
presentation/assets/video/<name>.mp4 (H.264 High, yuv420p, +faststart, no audio, <= 12 MB) with the poster
<name>.jpg taken from the master at the representative moment. The whole run is below-normal priority (the
render agent shares this PC); renders run one at a time. --draft renders at draft quality into renders/ only.
"""

import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VIDEO = HERE.parent / "assets" / "video"
CLI = Path.home() / ".claude" / "skills" / "hyperframes" / "scripts" / "plugin-cli.mjs"
CLI_VERSION = "0.9.107"
MAX_BYTES = 12_000_000
# name: (start, end) in the reel (index.html), poster time inside the video (0: the deck autoplays loops)
REEL = {
    "full-run": (0, 33.4, 0.0),
    "softmotion": (33.4, 45.4, 0.0),
    "camera-eye": (45.4, 66.2, 0.0),
    "defect-sorting": (66.2, 82.2, 0.0),
    "fault-scenario-estop": (82.2, 102.409, 0.0),
    "fault-scenario-door": (102.409, 122.601, 0.0),
    "fault-scenario-bridge": (122.601, 143.613, 0.0),
    "fault-scenario-binfull": (143.613, 156.465, 0.0),
}


def below_normal() -> None:
    if os.environ.get("HF_FULL_PRIORITY") == "1":  # the owner gave the machine to the renders
        return
    if os.name == "nt":
        k = ctypes.windll.kernel32
        k.SetPriorityClass(k.GetCurrentProcess(), 0x00004000)  # BELOW_NORMAL_PRIORITY_CLASS


def run(cmd: list[str]) -> None:
    print("  $", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, cwd=HERE)


def probe(f: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,nb_frames,pix_fmt,codec_name",
                          "-show_entries", "format=duration,size", "-of", "json", str(f)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def poster(video: Path) -> None:
    """<video>.jpg = the delivered file's own first frame (the deck shows it before playback and in ?static)."""
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-frames:v", "1", "-q:v", "2",
         video.with_suffix(".jpg")])


def deliver(name: str, draft: bool) -> None:
    a, b, poster_t = REEL[name]
    master = HERE / "renders" / f"{name}_{'draft' if draft else 'master'}.mp4"
    master.parent.mkdir(exist_ok=True)
    run(["node", CLI, "--cli-version", CLI_VERSION, "render", "--start", a, "--end", b, "--workers", os.environ.get("HF_WORKERS", "3"),
         "--quality", "draft" if draft else "delivery", "-o", master, "--quiet"])
    print("  master:", probe(master)["format"])
    if draft:
        return
    dur = b - a
    out = VIDEO / f"{name}.mp4"
    common = ["-an", "-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-pix_fmt", "yuv420p",
              "-g", "60", "-movflags", "+faststart", "-threads", "6"]
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", master, *common, "-crf", "19", out])
    if out.stat().st_size > MAX_BYTES:  # two-pass to the size cap
        kbps = int(MAX_BYTES * 0.95 * 8 / dur / 1000)
        log = HERE / "renders" / f"{name}_2pass"
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", master, *common, "-b:v", f"{kbps}k",
             "-pass", "1", "-passlogfile", log, "-f", "mp4", os.devnull])
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", master, *common, "-b:v", f"{kbps}k",
             "-pass", "2", "-passlogfile", log, out])
    poster(out)
    if name == "camera-eye":  # slide 14's near-square slot (936 x 868): the part is centred, crop the middle
        sq = VIDEO / f"{name}-square.mp4"
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", master, "-vf", "crop=1164:1080:378:0",
             *common, "-crf", "19", sq])
        poster(sq)
    info = probe(out)
    print(f"  {out.name}: {int(info['format']['size']) / 1e6:.2f} MB, {info['format']['duration']} s,",
          info["streams"][0])


def main() -> None:
    below_normal()
    if "--posters" in sys.argv:  # re-export every poster from its delivered video
        for v in sorted(VIDEO.glob("*.mp4")):
            poster(v)
        return
    draft = "--draft" in sys.argv
    for name in [n for n in sys.argv[1:] if not n.startswith("--")]:
        print(name, flush=True)
        deliver(name, draft)


if __name__ == "__main__":
    main()
