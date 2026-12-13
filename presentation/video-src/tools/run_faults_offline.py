"""Detached runner: waits for the fault robot clips, then renders the four fault-scenario videos, one at a time.

Start (from presentation/video-src), detached so it survives the agent and works offline:
    powershell -File tools/start_faults_offline.ps1
or in the foreground:  python -I tools/run_faults_offline.py [--once]

For each fault in order (estop, door, bridge, binfull):
  1. wait until presentation/assets/renders/clips/fault-scenario-<fault>/ holds fs-<fault>.mp4, clip.json and a
     DONE marker (a file named DONE, DONE.txt or fs-<fault>.done), written by the render agent when the clip is final;
  2. tools/fault_variants.py (picks up the clip's recording offset), tools/sync_assets.py (copies the clip in);
  3. tools/deliver.py fault-scenario-<fault> (render, encode, frame-0 poster) -> presentation/assets/video/;
  4. check: duration = the timing file's duration_s, 1920 x 1080, faststart, poster = frame 0, size <= 12 MB.
A fault whose video is newer than its clip and passes the check is skipped, so a restart resumes where it stopped.
Progress: logs/run_faults.log (text) and logs/faults_status.json (per fault: waiting / rendering / done / failed).
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
DECK = HERE.parent
CLIPS = DECK / "assets" / "renders" / "clips"
VIDEO = DECK / "assets" / "video"
LOGS = HERE / "logs"
FAULTS = ["estop", "door", "bridge", "binfull"]
POLL_S = 20
MAX_WAIT_S = 8 * 3600
STATUS = LOGS / "faults_status.json"


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    try:
        print(line, flush=True)
    except (OSError, ValueError):  # detached: no console
        pass
    with open(LOGS / "run_faults.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def set_status(fault: str, state: str, **extra: object) -> None:
    s = json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
    s[fault] = {"state": state, "at": f"{datetime.now():%Y-%m-%d %H:%M:%S}", **extra}
    s["_runner"] = {"pid": os.getpid(), "updated": f"{datetime.now():%Y-%m-%d %H:%M:%S}"}
    STATUS.write_text(json.dumps(s, indent=2), encoding="utf-8")


def ready(fault: str) -> bool:
    d = CLIPS / f"fault-scenario-{fault}"
    marker = any((d / m).exists() for m in ("DONE", "DONE.txt", f"fs-{fault}.done"))
    return marker and (d / f"fs-{fault}.mp4").exists() and (d / "clip.json").exists()


def run(args: list[str], name: str) -> None:
    env = dict(os.environ, npm_config_prefer_offline="true", HYPERFRAMES_NO_UPDATE_CHECK="1", HF_FULL_PRIORITY="1",
               HF_WORKERS="6")
    with open(LOGS / f"{name}.log", "a", encoding="utf-8") as out:
        out.write(f"\n===== {datetime.now():%H:%M:%S}  {' '.join(args)}\n")
        out.flush()
        subprocess.run([sys.executable, "-I", *args], cwd=HERE, env=env, stdout=out, stderr=subprocess.STDOUT, check=True)


def check(fault: str) -> dict:
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    v = VIDEO / f"fault-scenario-{fault}.mp4"
    timing = json.loads((VIDEO / f"fault-scenario-{fault}.timing.json").read_text(encoding="utf-8"))
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,codec_type",
                                      "-show_entries", "format=duration,size", "-of", "json", str(v)],
                                     capture_output=True, text=True, check=True).stdout)
    head = v.read_bytes()[:400000]
    cap = cv2.VideoCapture(str(v))
    ok, f0 = cap.read()
    poster = cv2.imread(str(v.with_suffix(".jpg")))
    diff = float(np.abs(f0.astype(float) - poster.astype(float)).mean()) if ok and poster is not None else 999.0
    st = info["streams"]
    res = {
        "duration": float(info["format"]["duration"]), "expected": timing["duration_s"],
        "size_mb": round(int(info["format"]["size"]) / 1e6, 2), "w": st[0]["width"], "h": st[0]["height"],
        "streams": [s["codec_type"] for s in st], "faststart": head.find(b"moov") < head.find(b"mdat"),
        "poster_diff": round(diff, 2),
    }
    res["ok"] = (abs(res["duration"] - res["expected"]) < 0.05 and res["w"] == 1920 and res["h"] == 1080
                 and res["streams"] == ["video"] and res["faststart"] and res["poster_diff"] < 4 and res["size_mb"] <= 12)
    return res


def done_already(fault: str) -> bool:
    v = VIDEO / f"fault-scenario-{fault}.mp4"
    clip = CLIPS / f"fault-scenario-{fault}" / f"fs-{fault}.mp4"
    if not (v.exists() and clip.exists() and v.stat().st_mtime > clip.stat().st_mtime):
        return False
    try:
        return check(fault)["ok"]
    except Exception:  # noqa: BLE001
        return False


def main() -> None:
    LOGS.mkdir(exist_ok=True)
    once = "--once" in sys.argv
    log(f"runner start (pid {os.getpid()})")
    for fault in FAULTS:
        if done_already(fault):
            log(f"{fault}: already rendered and checked, skipped")
            set_status(fault, "done", check=check(fault))
            continue
        t0 = time.time()
        set_status(fault, "waiting")
        while not ready(fault):
            if once or time.time() - t0 > MAX_WAIT_S:
                log(f"{fault}: clip not ready, stopping")
                set_status(fault, "waiting", note="clip not ready when the runner stopped")
                return
            time.sleep(POLL_S)
        log(f"{fault}: clip ready, building")
        set_status(fault, "rendering")
        try:
            run(["tools/fault_variants.py"], fault)
            run(["tools/sync_assets.py"], fault)
            run(["tools/deliver.py", f"fault-scenario-{fault}"], fault)
            res = check(fault)
        except Exception as e:  # noqa: BLE001
            log(f"{fault}: FAILED ({e}); see logs/{fault}.log")
            set_status(fault, "failed", error=str(e))
            continue
        log(f"{fault}: {'done' if res['ok'] else 'CHECK FAILED'} {res}")
        set_status(fault, "done" if res["ok"] else "failed", check=res)
    log("runner finished")


if __name__ == "__main__":
    main()
