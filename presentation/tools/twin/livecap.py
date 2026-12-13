"""Live capture on the real soft-PLC: HMI stills (slides 10-13) and the four fault runs.

The robot side is recorded with ``record_trajectory.py`` (through ``livecap_rec.py``, which writes
the recording's time zero), the PLC's state with ``livecap_mon.py`` (OPC UA), and the operator
works the native CODESYS WebVisu HMI in Chrome (Playwright, 1920 x 1080, device scale 1): the HMI
draws on canvases, so every click goes to coordinates measured on 1920 x 1080 screenshots. Every
screenshot is masked (the CODESYS "Demo mode" badge and the frame's top-right "Login" button are
painted with the top bar's white) and every click, screenshot and state change is stamped in
seconds of the recording.

Run with the system Python (playwright, Pillow), the soft-PLC running and the application in
Stopped:
    python livecap.py stills                 # Part A -> assets/hmi/*.png, capture log
    python livecap.py fault estop|door|bridge|binfull [--fault-at S]
                                             # Part B -> assets/shots/fault/<fault>/*.png,
                                             #           recordings/fault_<fault>.*, ops log
``--repo`` is the airc checkout the twin runs from (default C:/dev/airc-livecap). After each run:
``plc_park.py`` (the cell back to Stopped) and ``inspect_recording.py``.
"""

import argparse
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw
from playwright.sync_api import Page, sync_playwright

HERE = Path(__file__).resolve().parent
DECK = HERE.parents[1]  # presentation/
URL = "http://127.0.0.1:8081/webvisu.htm"
WHITE = (255, 255, 255)
MASK = (1735, 5, 1909, 77)  # "Demo mode" badge (1749..1909 x 10..50) + frame "Login" (1742..1897 x 17..70)

# --- HMI coordinates (px of the 1920 x 1080 page) ----------------------------------------------
RAIL = {"overview": (62, 140), "robot": (62, 235), "alarms": (62, 328), "system": (62, 420)}
ROLE = {"Operator": (312, 229), "Maintenance": (582, 229), "Engineer": (853, 229)}
PIN = {"Operator": "1111", "Maintenance": "2222", "Engineer": "3333"}  # demo PINs (GVL_Config)
KEY = {**{str(d): (205 + round(75.4 * (d - 1)), 447) for d in range(1, 10)}, "0": (884, 447), "C": (959, 447)}
LOGIN, LOGOUT, SHIFT_RESET = (705, 665), (900, 665), (1243, 665)
ACK, CLEAR, ABORT, EMPTY = (1477, 734), (1746, 734), (1477, 815), (1746, 815)
RESET, START, STOP = (1371, 1031), (1584, 1031), (1797, 1031)  # bottom bar of the 1920-wide pages
ALARM_PENDING_LAMP = (1351, 862)  # Overview, Safety card

STATE = {1: "CLEARING", 2: "STOPPED", 3: "STARTING", 4: "IDLE", 5: "SUSPENDED", 6: "EXECUTE",
         7: "STOPPING", 8: "ABORTING", 9: "ABORTED", 10: "HOLDING", 11: "HELD", 12: "UNHOLDING",
         13: "SUSPENDING", 14: "UNSUSPENDING", 15: "RESETTING", 16: "COMPLETING", 17: "COMPLETE"}
ALARM = ["None", "EStop", "DoorOpen", "BridgeLost", "AxisGroupError", "ConveyorError",
         "FollowingErrorWarn", "FollowingErrorFault", "FeedbackStale", "VacuumNoGrip", "VacuumLost",
         "PartMissed", "BinFull", "VisionMissing", "DecisionFallback", "LowConfidence", "QueueOverflow"]
ADVICE = ["None", "ReleaseEStop", "CloseDoor", "CheckBridge", "EmptyBin", "CheckGripper", "CheckVision",
          "CheckRobot", "CallMaintenance"]
ADVICE_TEXT = ["", "Release the emergency stop", "Close the safety door", "Check the twin bridge",
               "Empty the full bin", "Check the gripper", "Check the camera", "Check the robot",
               "Call maintenance"]


class Live:
    """One run: monitor, recorder, browser and the event log on the recording's clock."""

    def __init__(self, repo: Path, name: str, workdir: Path) -> None:
        self.repo, self.name, self.work = repo, name, workdir
        self.work.mkdir(parents=True, exist_ok=True)
        self.py = repo / ".venv" / "Scripts" / "python.exe"
        self.sync = self.work / f"{name}.sync.json"
        self.sync.unlink(missing_ok=True)
        self.events: list[dict[str, Any]] = []
        self.mon: list[dict[str, Any]] = []
        self.latest: dict[str, Any] = {}
        self.t0: float | None = None
        self.procs: list[subprocess.Popen] = []
        self.page: Page | None = None
        self.vacuum_rises = 0

    # --- processes -------------------------------------------------------------------------------
    def start_monitor(self) -> None:
        p = subprocess.Popen([str(self.py), str(HERE / "livecap_mon.py")], cwd=self.repo,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self.procs.append(p)

        def read() -> None:
            assert p.stdout is not None
            for line in p.stdout:
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "read_failed" in d:
                    continue
                if self.latest and d.get("vacuum_on") and not self.latest.get("vacuum_on"):
                    self.vacuum_rises += 1
                self.mon.append(d)
                self.latest = d

        threading.Thread(target=read, daemon=True).start()
        self.wait(lambda s: "state" in s, 20, "monitor")

    def start_recorder(self, out: Path, run_args: list[str], start_after: float, stop_lead: float) -> subprocess.Popen:
        log = out.with_suffix(".log").open("w", encoding="utf-8")
        cmd = [sys.executable, "tools/uv_run.py", "--group", "vision", "python", str(HERE / "livecap_rec.py"),
               str(self.sync), "--out", str(out), "--operate", "--start-after", str(start_after),
               "--stop-lead", str(stop_lead), "--", *run_args]
        p = subprocess.Popen(cmd, cwd=self.repo, stdout=log, stderr=subprocess.STDOUT)
        self.procs.append(p)
        self.log("recorder_launch", cmd=" ".join(cmd[4:]))
        return p

    def wait_t0(self, timeout: float = 240) -> None:
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            if self.sync.exists():
                try:
                    self.t0 = json.loads(self.sync.read_text(encoding="utf-8"))["t0_perf"]
                    print(f"[{self.name}] recording t0 = {self.t0:.3f}", flush=True)
                    return
                except (json.JSONDecodeError, KeyError):
                    pass
            time.sleep(0.1)
        raise TimeoutError("the recorder never started its bridge cycle")

    def stop(self) -> None:
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
        for p in self.procs:
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()

    # --- clock and log ---------------------------------------------------------------------------
    def rt(self, perf: float | None = None) -> float | None:
        perf = time.perf_counter() if perf is None else perf
        return None if self.t0 is None else round(perf - self.t0, 3)

    def log(self, kind: str, perf: float | None = None, **data: Any) -> dict[str, Any]:  # noqa: ANN401
        perf = time.perf_counter() if perf is None else perf
        e = {"perf": round(perf, 4), "kind": kind, **data}
        self.events.append(e)
        t = self.rt(perf)
        print(f"[{self.name}] {'' if t is None else f'{t:8.2f}'} {kind} {json.dumps(data)[:160]}", flush=True)
        return e

    def state(self) -> int:
        return int(self.latest.get("state", 0))

    def wait(self, pred: Any, timeout: float, what: str) -> bool:  # noqa: ANN401
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            if self.latest and pred(self.latest):
                return True
            time.sleep(0.03)
        self.log("timeout", what=what, state=STATE.get(self.state()))
        return False

    def wait_state(self, states: set[int], timeout: float) -> bool:
        return self.wait(lambda s: s["state"] in states, timeout, "state " + "/".join(STATE[x] for x in states))

    def sleep_until(self, t_rec: float) -> None:
        assert self.t0 is not None
        while time.perf_counter() - self.t0 < t_rec:
            time.sleep(0.02)

    # --- browser ---------------------------------------------------------------------------------
    def open_hmi(self, pw: Any) -> None:  # noqa: ANN401
        self.browser = pw.chromium.launch(channel="chrome", headless=True)
        ctx = self.browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        self.page = ctx.new_page()
        self.page.goto(URL)
        self.page.wait_for_selector("#cdsCanvas_1", timeout=30000)
        time.sleep(5)  # the visualization's first full paint
        self.log("hmi_open", url=URL, viewport="1920x1080", dpr=1)

    def close_hmi(self) -> None:
        self.browser.close()

    def click(self, target: str, xy: tuple[int, int], settle: float = 0.0) -> None:
        assert self.page is not None
        m = self.page.mouse
        m.move(*xy)
        perf = time.perf_counter()
        m.down()
        time.sleep(0.12)
        m.up()
        self.log("click", perf, target=target, x=xy[0], y=xy[1])
        if settle:
            time.sleep(settle)

    def go(self, page: str, settle: float = 0.9) -> None:
        self.click("rail:" + page, RAIL[page], settle)

    def shot(self, path: Path, note: str, **extra: Any) -> Image.Image:  # noqa: ANN401
        assert self.page is not None
        a = time.perf_counter()
        png = self.page.screenshot(type="png")
        b = time.perf_counter()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".raw.png")
        tmp.write_bytes(png)
        im = Image.open(tmp).convert("RGB")
        tmp.unlink()
        assert im.size == (1920, 1080), im.size
        ImageDraw.Draw(im).rectangle((MASK[0], MASK[1], MASK[2] - 1, MASK[3] - 1), fill=WHITE)
        im.save(path, optimize=True)
        s = self.latest
        self.log("shot", (a + b) / 2, file=_rel(path), note=note,
                 plc_state=STATE.get(s.get("state", 0)), alarm=ALARM[s.get("alarm", 0)],
                 advice=ADVICE[s.get("triage_advice", 0)], advice_ai=s.get("triage_ai"),
                 advice_conf=s.get("triage_conf"), **extra)
        return im

    def login(self, role: str, settle: float = 1.0) -> None:
        self.go("system")
        self.click("role:" + role, ROLE[role], 0.45)
        for d in PIN[role]:
            self.click("pin", KEY[d], 0.3)
        self.click("log_in", LOGIN, settle)

    def logout(self) -> None:
        self.go("system")
        self.click("log_out", LOGOUT, 0.8)

    # --- output ----------------------------------------------------------------------------------
    def timeline(self) -> dict[str, Any]:
        """Events and the PLC's state changes in seconds of the recording."""
        def t(perf: float) -> float:
            assert self.t0 is not None
            return round(perf - self.t0, 3)

        states, prev = [], None
        for d in self.mon:
            if d["state"] != prev:
                states.append({"t": t(d["perf"]), "eState": STATE.get(d["state"], str(d["state"])),
                               "newest_alarm": ALARM[d["alarm"]]})
                prev = d["state"]
        triage, prev_seq = [], None
        for d in self.mon:
            if d["triage_seq"] != prev_seq:
                if prev_seq is not None:
                    triage.append({"t": t(d["perf"]), "advice": ADVICE[d["triage_advice"]],
                                   "text": ADVICE_TEXT[d["triage_advice"]], "for_alarm": ALARM[d["triage_alarm"]],
                                   "source": "THX-02" if d["triage_ai"] else "Rule",
                                   "confidence": d["triage_conf"]})
                prev_seq = d["triage_seq"]
        inputs, prev_in = [], None
        for d in self.mon:
            cur = {k: d[k] for k in ("estop_ok", "door_closed", "twin_active", "bin_full", "bin_empty_seq")}
            if cur != prev_in:
                inputs.append({"t": t(d["perf"]), **cur})
                prev_in = cur
        events = [{"t": t(e["perf"]), **{k: v for k, v in e.items() if k != "perf"}} for e in self.events]
        return {"eState": states, "triage": triage, "inputs": inputs, "events": events}


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(DECK)).replace("\\", "/")
    except ValueError:
        return str(path)


def lamp_lit(im: Image.Image, xy: tuple[int, int]) -> bool:
    r, g, b = im.getpixel(xy)[:3]
    return not (r > 235 and g > 235 and b > 235)


# =================================================================================================
def stills(args: argparse.Namespace) -> None:
    rec_dir = HERE / "recordings"
    out = rec_dir / "hmi_stills"
    hmi = DECK / "assets" / "hmi"
    t_estop = args.estop_at
    scen = HERE / "scenarios" / "deck_stills.yaml"
    scen.parent.mkdir(parents=True, exist_ok=True)
    d = yaml_load(args.repo / "config/scenarios/p6_quality.yaml")
    d.update(name="deck_stills", duration_s=args.duration,
             faults=[{"at_s": t_estop, "kind": "estop", "duration_s": 120}])
    d["spawn"]["defects"] = {"rework": 0.05, "scrap": 0.05}
    scen.write_text("# live capture scenario (Part A stills): p6_quality with 5 % rework + 5 % scrap,\n"
                    "# an E-stop held at the end for the Alarms capture\n" + yaml_dump(d), encoding="utf-8")
    live = Live(args.repo, "stills", rec_dir)
    try:
        live.start_monitor()
        with sync_playwright() as pw:
            live.open_hmi(pw)
            live.logout()
            live.go("overview")
            rec = live.start_recorder(out, ["--vision", "yoloe", "--decision", "thx02", "--scenario", str(scen),
                                            "--duration", str(args.duration)], 3.0, 25.0)
            live.wait_t0()
            live.wait_state({6}, 90)
            live.log("execute", t_rec=live.rt())
            probe = HERE / "recordings" / "stills_probe"
            t_capture = t_estop - 85
            k = 0
            while live.rt() < t_capture:  # progress probes (not deliverables)
                time.sleep(min(60, max(0.1, t_capture - live.rt())))
                if live.rt() < t_capture - 5:
                    live.shot(probe / f"probe_{k}.png", "progress probe")
                    k += 1
            # overview: Operator, warnings acknowledged
            live.login("Operator")
            for attempt in range(3):
                live.go("alarms")
                live.click("ack_all", ACK, 1.2)
                live.go("overview", 2.5)
                im = live.shot(hmi / "overview.png", "Part A overview", attempt=attempt)
                if not lamp_lit(im, ALARM_PENDING_LAMP):
                    break
                live.log("alarm_pending_lit", attempt=attempt)
            live.go("robot", 2.0)
            live.shot(hmi / "robot.png", "Part A robot")
            live.login("Engineer", 1.5)
            live.shot(hmi / "system_engineer.png", "Part A system, Engineer logged in")
            live.click("log_out", LOGOUT, 0.8)
            live.click("role:Operator", ROLE["Operator"], 1.2)
            live.shot(hmi / "system.png", "Part A system, logged out")
            live.go("overview")
            seq0 = live.latest.get("triage_seq")
            live.wait_state({8, 9}, t_estop - live.rt() + 15)
            live.log("left_execute", state=STATE[live.state()])
            live.go("alarms", 0.5)
            live.wait(lambda s: s["triage_seq"] != seq0 and s["triage_advice"] != 0, 12, "advice")
            time.sleep(1.2)
            live.shot(hmi / "alarms.png", "Part A alarms, E-stop pending with advice")
            time.sleep(4)
            live.shot(probe / "alarms_later.png", "Part A alarms 4 s later")
            live.close_hmi()
        rec.wait(args.duration + 120)
    finally:
        live.stop()
        (rec_dir / "hmi_stills.capture.json").write_text(json.dumps(
            {"t0_perf": live.t0, **(live.timeline() if live.t0 else {"events": live.events})}, indent=1),
            encoding="utf-8")


def yaml_load(p: Path) -> dict:
    import yaml  # noqa: PLC0415

    return yaml.safe_load(p.read_text(encoding="utf-8"))


def yaml_dump(d: dict) -> str:
    import yaml  # noqa: PLC0415

    return yaml.safe_dump(d, sort_keys=False)


# =================================================================================================
FAULT_KIND = {"estop": "estop", "door": "door_open", "bridge": "lose_bridge"}
FIXED = {"estop": lambda s: s["estop_ok"], "door": lambda s: s["door_closed"]}


def fault(args: argparse.Namespace) -> None:
    k = args.fault
    rec_dir = HERE / "recordings"
    out = rec_dir / f"fault_{k}"
    shots = DECK / "assets" / "shots" / "fault" / k
    base = args.repo / "config/scenarios/p2_faults.yaml"
    if k == "binfull":
        faults: list[dict] = []
        capacity = 3
        stop_at = args.fault_at + 45
    else:
        faults = [{"at_s": args.fault_at, "kind": FAULT_KIND[k], "duration_s": args.fix_after}]
        capacity = 30
        stop_at = args.fault_at + 75
    stop_lead = 20.0
    duration = stop_at + stop_lead
    scen = HERE / "scenarios" / f"fault_{k}.yaml"
    d = yaml_load(base)
    d.update(name=f"fault_{k}", seed=args.seed, duration_s=duration, bin_capacity=capacity, faults=faults)
    note = (f"bins hold {capacity} parts; seed {args.seed}: B A A A A A B C ..., the first part passes unpicked, "
            "so the third placed part (Type A) fills the Type A bin"
            if k == "binfull" else f"{FAULT_KIND[k]} at {args.fault_at} s for {args.fix_after} s")
    scen.parent.mkdir(parents=True, exist_ok=True)
    scen.write_text(f"# live capture scenario (Part B, {k}): the p2_faults supply with seed {args.seed}; {note}\n"
                    + yaml_dump(d), encoding="utf-8")
    live = Live(args.repo, f"fault_{k}", rec_dir)
    n = 0

    def shot(name: str, note: str) -> None:
        nonlocal n
        live.shot(shots / f"{name}.png", note, order=n)
        n += 1

    try:
        live.start_monitor()
        with sync_playwright() as pw:
            live.open_hmi(pw)
            live.logout()
            live.go("overview")
            rec = live.start_recorder(out, ["--vision", "yoloe", "--decision", "thx02", "--scenario", str(scen),
                                            "--duration", str(duration)], 3.0, stop_lead)
            live.wait_t0()
            live.wait_state({6}, 90)
            live.log("execute", t_rec=live.rt())
            # pre-roll: the start-up warnings (first part's late AI decision, part passed unpicked)
            # are acknowledged, so only the fault's own alarm shows; then logged out again
            live.sleep_until(args.preroll_at)
            live.login("Operator", 0.8)
            live.go("alarms", 0.8)
            live.click("ack_all", ACK, 1.0)
            live.logout()
            live.go("overview")
            if k == "binfull":  # the third placed part fills its bin when it is released
                live.wait(lambda s: live.vacuum_rises >= 3, args.fault_at + 60, "third grip")
                time.sleep(1.0)
                seq0 = live.latest.get("triage_seq")
                shot("0", "Overview, Execute, before the fault")
                live.wait_state({13, 5}, 30)
            else:
                live.sleep_until(args.fault_at - 1.2)
                seq0 = live.latest.get("triage_seq")
                shot("0", "Overview, Execute, before the fault")
                live.wait_state({8, 9}, 10)
            live.log("left_execute", state=STATE[live.state()], alarm=ALARM[live.latest["alarm"]])
            time.sleep(0.7)
            shot("0a", "Overview right after the fault")
            time.sleep(0.6)
            live.go("alarms", 0.8)
            got = live.latest.get("triage_seq") != seq0 and live.latest.get("triage_advice")
            if not got:
                shot("1a", "Alarms page, alarm shown, advice not yet")
                live.wait(lambda s: s["triage_seq"] != seq0 and s["triage_advice"] != 0, 25, "advice")
                time.sleep(0.9)
            live.log("advice_seen", advice=ADVICE[live.latest["triage_advice"]], ai=live.latest["triage_ai"],
                     conf=live.latest["triage_conf"])
            shot("1", "Alarms page, alarm and advice")
            if k in FIXED:
                live.wait(FIXED[k], args.fix_after + 10, "cause fixed")
                time.sleep(0.9)
                shot("1b", "Alarms page, the cause removed")
            time.sleep(1.0)
            if k == "binfull":
                live.login("Maintenance")
                shot("1c", "System page, Maintenance logged in")
                live.go("alarms", 1.0)
                live.click("empty_full_bins", EMPTY, 0.9)
                shot("2", "Alarms page after Empty full bins")
                live.wait_state({6}, 30)
                live.go("overview", 0.9)
                shot("3", "Overview, back in Execute")
            else:
                live.login("Operator")
                shot("1c", "System page, Operator logged in")
                live.go("alarms", 1.0)
                live.click("ack_all", ACK, 1.2)
                shot("2", "Alarms page after Acknowledge all")
                live.login("Maintenance")
                shot("2a", "System page, Maintenance logged in")
                live.go("alarms", 1.0)
                live.click("clear", CLEAR)
                live.wait_state({2}, 20)
                time.sleep(0.8)
                shot("3", "Alarms page after Clear: Stopped")
                time.sleep(0.6)
                live.click("reset", RESET)
                live.wait_state({4}, 20)
                time.sleep(0.8)
                shot("4", "Alarms page after Reset: Idle")
                time.sleep(0.6)
                live.click("start", START)
                live.wait_state({3, 6}, 10)
                time.sleep(0.5)
                shot("4a", "Alarms page after Start: Starting")
                live.go("overview")
                live.wait_state({6}, 60)
                time.sleep(0.8)
                shot("5", "Overview, back in Execute")
            live.log("recovered", state=STATE[live.state()])
            time.sleep(6)
            live.shot(rec_dir / f"fault_{k}_probe_end.png", "probe: Overview 6 s after recovery")
            live.close_hmi()
        rec.wait(duration + 120)
    finally:
        live.stop()
        (rec_dir / f"fault_{k}.capture.json").write_text(json.dumps(
            {"t0_perf": live.t0, "scenario": str(scen), **(live.timeline() if live.t0 else {"events": live.events})},
            indent=1), encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", type=Path, default=Path("C:/dev/airc-livecap"))
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stills")
    s.add_argument("--estop-at", type=float, default=360.0, help="E-stop for the Alarms capture (s of the run)")
    s.add_argument("--duration", type=float, default=420.0)
    f = sub.add_parser("fault")
    f.add_argument("fault", choices=["estop", "door", "bridge", "binfull"])
    f.add_argument("--fault-at", type=float, default=45.0, help="fault time (s of the run); binfull: expected")
    f.add_argument("--fix-after", type=float, default=6.0, help="the cause is removed this long after the fault")
    f.add_argument("--seed", type=int, default=59, help="part supply seed (p2_faults: 43)")
    f.add_argument("--preroll-at", type=float, default=28.0, help="log in, acknowledge the start-up warnings, log out")
    a = p.parse_args()
    {"stills": stills, "fault": fault}[a.cmd](a)


if __name__ == "__main__":
    main()
