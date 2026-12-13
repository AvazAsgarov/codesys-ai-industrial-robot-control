"""Write the fault-scenario compositions (one per fault) and their timing files from the live runs.

Run from presentation/video-src:  python -I tools/fault_variants.py

Inputs per fault (written by the live-capture agent):
- presentation/assets/video/fault-scenario-<fault>.ops.json: event times, eState changes, operator clicks,
  screenshot times, button boxes measured on the new HMI build, the video start (fault at 3.0 s);
- presentation/assets/shots/fault/<fault>/<name>.png: HMI captures (copied to assets/hmi/<fault>/ by sync_assets.py);
- presentation/assets/renders/clips/fault-scenario-<fault>/fs-<fault>.mp4 (+ clip.json): the robot, recorded run.

The operator's real walk takes about 30 s (11 s for bin-full). The film keeps real time inside each segment and cuts
between operator steps; a clock on the robot pane shows the real time since the fault, so every cut shows its jump.
-> compositions/fault-scenario-<fault>.html, presentation/assets/video/fault-scenario-<fault>.timing.json
"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
DECK = HERE.parent
VIDEO = DECK / "assets" / "video"
CLIPS = DECK / "assets" / "renders" / "clips"

# HMI px, measured on the new build (ops.json hmi_boxes_measured)
P1 = lambda i: [160, round(165 + 43.6 * i, 1), 300, 44]       # noqa: E731  P1 critical rows
ADV = lambda i: [160, round(600 + 43.6 * i, 1), 330, 44]      # noqa: E731  advice rows
CONF = [1040, 840, 260, 80]                                     # THX-02 confidence value
BTN = {"ack": [1350, 701, 255, 67], "clear": [1619, 701, 255, 67], "empty": [1619, 782, 255, 67],
       "reset": [1272, 999, 199, 67], "start": [1485, 999, 199, 67]}
P3_BIN_FULL = [1344, 252, 250, 44]
# the robot pane: the render agent's window for the pulled-back fault camera, in 1920-wide frame px [x0, width]
ROBOT_WIN = [510, 900]   # x 510-1410: the arm stays inside x 550-1370 in all four runs
ROBOT_W = ROBOT_WIN[1]
HMI_W = 1920 - 14 - ROBOT_W
# HMI camera framings [scale, cx, cy] in the HMI pane
CAM = {"OV": [1.2, 600, 450], "P1": [1.6, 420, 338], "P3": [1.6, 1500, 338], "ADV": [1.6, 430, 720],
       "SRC": [1.6, 1180, 720], "HND": [1.6, 1576, 640], "BAR": [1.6, 1460, 742]}

VARIANTS = {
    "estop": dict(alarm=[P1(0)], advice=ADV(0), enum="ReleaseEStop", level="alarm",
                  cause=("GVL_Bridge.", "xEStopOk", "FALSE", "TRUE")),
    "door": dict(alarm=[P1(1)], advice=ADV(1), enum="CloseDoor", level="alarm",
                 cause=("GVL_Bridge.", "xDoorClosed", "FALSE", "TRUE")),
    # after the bridge returns, the newest alarm is the frozen twin's following error: THX-02 advises Check the robot
    "bridge": dict(alarm=[P1(2), P1(4)], advice=ADV(6), enum="CheckRobot", level="alarm",
                   cause=("PRG_Main.fbCell.fbWatchdog.", "xLost", "TRUE", "FALSE"), chip_px=25),
    "binfull": dict(alarm=[P3_BIN_FULL], advice=ADV(3), enum="EmptyBin", level="warn",
                    cause=("GVL_Bridge.", "axBinFull[0]", "TRUE", "FALSE")),
}
ABORT_STATES = {"ABORTING": "alarm", "ABORTED": "alarm", "SUSPENDING": "warn", "SUSPENDED": "warn", "EXECUTE": "ok"}


def plan(k: str, v: dict, ops: dict) -> dict:
    """Segments of real time, the HMI captures, camera, ring and chip times, all in real seconds r
    (r = recording time - the ops file's suggested video start; the fault is at r = 3.0)."""
    s0 = ops["suggested_video_start"]
    E = dict(ops["fault_variants_E"])
    shots = {s["name"]: s for s in ops["screenshots"]}
    adv_ring = max(E["alarms"], E["advice"]) + 1.3
    conf_ring = adv_ring + 1.1
    if ops["kind"] == "abort":
        s1_end = max(E["fixed"], conf_ring) + 1.6
        segs = [(0.5, s1_end), (E["ack"] - 0.6, E["ack"] + 1.4), (E["clear"] - 0.6, E["start"] + 0.85),
                (E["execute"] - 0.1, E["execute"] + 3.0)]
        caps = [("0", 0), ("0a", E["fault"] + 0.35), ("1a" if "1a" in shots else "1", E["alarms"])]
        if "1a" in shots:
            caps.append(("1", E["advice"]))
        if "1b" in shots:
            caps.append(("1b", E["fixed"]))
        caps += [("2", E["ack"] + 0.2), ("3", E["clear"] + 0.2), ("4", E["reset"] + 0.2), ("4a", E["start"] + 0.2),
                 ("5", E["execute"] - 0.1)]
        pans = [(0, 0, "OV"), (E["alarms"], 0, "P3" if k == "binfull" else "P1"),
                (adv_ring - 0.45, 0.8, "ADV"), (conf_ring - 0.45, 0.8, "SRC"),
                (segs[1][0], 0, "HND"), (segs[2][0], 0, "HND"), (E["reset"] - 1.0, 0.8, "BAR"), (segs[3][0], 0, "OV")]
        ring = [("in", E["alarms"] + 0.4, v["alarm"][0])]
        if len(v["alarm"]) > 1:
            ring.append(("glide", max(E["alarms"] + 1.2, E["advice"] - 0.4), v["alarm"][1]))
        ring += [("glide", adv_ring, v["advice"]), ("glide", conf_ring, CONF)]
        if E["fixed"] > conf_ring:  # the cause is removed after the advice: back to the alarm row, its lamp changes
            pans.append((E["fixed"] - 0.6, 0.8, "P1"))
            ring.append(("glide", E["fixed"] - 0.5, v["alarm"][0]))
        ring += [("glide", E["ack"] - 0.5, BTN["ack"]), ("tap", E["ack"]), ("glide", E["clear"] - 0.5, BTN["clear"]),
                 ("tap", E["clear"]), ("glide", E["reset"] - 0.6, BTN["reset"]), ("tap", E["reset"]),
                 ("glide", E["start"] - 0.55, BTN["start"]), ("tap", E["start"])]
        ring_end = E["start"] + 0.8
        resume, border_end = E["start"], E["clear"] + 0.1
        steps = ["fault", "alarms", "advice", "fixed", "ack", "clear", "reset", "start", "execute"]
    else:
        segs = [(0.5, conf_ring + 1.2), (E["empty"] - 0.65, E["execute"] + 3.0)]
        caps = [("0", 0), ("0a", E["fault"] + 0.35), ("1", E["alarms"]), ("2", E["empty"] + 0.15),
                ("3", E["execute"] + 0.06)]
        pans = [(0, 0, "OV"), (E["alarms"], 0, "P3"), (adv_ring - 0.45, 0.8, "ADV"), (conf_ring - 0.45, 0.8, "SRC"),
                (segs[1][0], 0, "HND"), (E["execute"] + 0.06, 0, "OV")]
        ring = [("in", E["alarms"] + 0.4, v["alarm"][0]), ("glide", adv_ring, v["advice"]), ("glide", conf_ring, CONF),
                ("glide", E["empty"] - 0.5, BTN["empty"]), ("tap", E["empty"])]
        ring_end = E["empty"] + 0.9
        resume, border_end = E["unsuspend"], E["unsuspend"]
        steps = ["fault", "alarms", "advice", "empty", "fixed", "unsuspend", "execute"]
    return dict(E=E, s0=s0, segs=segs, caps=caps, pans=pans, ring=ring, ring_end=ring_end, resume=resume,
                border=(v["level"], E["fault"], border_end), steps=steps, adv_ring=adv_ring, s1_end=segs[0][1])


def comp_time(segs: list, r: float, snap: bool = True) -> float | None:
    """Real time r -> video time; a moment inside a cut lands on the next segment's start (snap) or is dropped."""
    t = 0.0
    for a, b in segs:
        if r < a:
            return t if snap else None
        if r <= b:
            return t + r - a
        t += b - a
    return t if snap else None


def html(k: str, v: dict, p: dict, head: str, clip_r0: float) -> str:
    x = f"fs{k[:2]}"
    segs = p["segs"]
    dur = round(sum(b - a for a, b in segs), 3)
    ns, name, bad, good = v["cause"]
    lv = v["level"]
    # HMI captures: one image clip per (capture, segment) piece
    caps = p["caps"] + [(None, 1e9)]
    imgs, seq = [], 0
    for (n, ra), (_, rb) in zip(caps, caps[1:]):
        for a, b in segs:
            lo, hi = max(ra, a), min(rb, b)
            if hi - lo > 1e-3:
                t0 = comp_time(segs, lo)
                imgs.append(f'        <img id="{x}-h{seq}" class="clip" src="assets/hmi/{k}/{n}.png" alt="" '
                            f'data-start="{t0:.3f}" data-duration="{hi - lo:.3f}" data-track-index="0" />')
                seq += 1
    # the robot: one clip per segment, at its own place in the recording
    robots = []
    for i, (a, b) in enumerate(segs):
        robots.append(f'        <video id="{x}-r{i}" class="clip" src="assets/footage/fs-{k}.mp4" '
                      f'data-start="{comp_time(segs, a):.3f}" data-duration="{b - a:.3f}" '
                      f'data-media-start="{a - clip_r0:.3f}" data-track-index="3" muted playsinline></video>')
    ct = lambda r: round(comp_time(segs, r), 3)  # noqa: E731
    pans = [[ct(r), d, c] for r, d, c in sorted(p["pans"], key=lambda q: q[0])]
    ring = [[rr[0], ct(rr[1])] + ([rr[2]] if len(rr) > 2 else []) for rr in sorted(p["ring"], key=lambda q: q[1])]
    cuts = [comp_time(segs, a) for a, _ in segs[1:]]
    for rr in ring:  # a glide right after a cut: the ring is already on its new box when the cut lands
        cut = next((c for c in cuts if c - 1e-6 <= rr[1] < c + 0.75), None)
        if rr[0] == "glide" and cut is not None:
            rr[0], rr[1] = "set", round(cut, 3)
    E = p["E"]
    lvl_bad = "alarm" if lv == "alarm" else "warn"
    table = {
        "dur": dur, "segs": [[ct(a), a - E["fault"], b - a] for a, b in segs], "cam": CAM, "pans": pans, "ring": ring,
        "ringIn": ct(E["alarms"] + 0.3), "ringOut": ct(p["ring_end"]),
        "adviceIn": ct(p["adv_ring"] + 0.15), "adviceOut": ct(p["s1_end"] - 0.45),
        "fault": ct(E["fault"]), "fixed": ct(E["fixed"]), "causeOut": ct(E["fixed"] + 1.3),
        "border": [p["border"][0], ct(p["border"][1]), ct(p["border"][2])], "resume": ct(p["resume"]),
        "cuts": [ct(a) for a, _ in segs[1:]],
    }
    head = (head.replace("HMI_Wpx", f"{HMI_W}px").replace("ROBOT_Lpx", f"{1920 - ROBOT_W}px")
            .replace("ROBOT_Wpx", f"{ROBOT_W}px"))
    script = (head.replace("#fs-estop", f"#{x}-cause").replace("#fs-advice", f"#{x}-advice")
              .replace("#fs-left", f"#{x}-left").replace("#fs-right", f"#{x}-right"))
    return f"""{script}
  <div id="root" data-composition-id="fault-scenario-{k}" data-width="1920" data-height="1080">
    <!-- ======== left: the operator HMI (live captures, new build) ======== -->
    <div class="fs-pane" id="{x}-left">
      <div class="fs-cam" data-layout-allow-overflow id="{x}-hcam">
{chr(10).join(imgs)}
        <!-- the operator's focus: from the alarm to the advice and over the buttons (HMI px) -->
        <div class="clip" id="{x}-ringwrap" data-start="{table['ringIn']:g}" data-duration="{round(table['ringOut'] - table['ringIn'], 3):g}" data-track-index="1">
          <svg class="fs-ring" viewBox="0 0 1920 1080"><rect id="{x}-ring" rx="12" /></svg>
        </div>
      </div>
      <div class="fs-ov clip" id="{x}-lov" data-start="{table['adviceIn'] - 0.05:.3f}" data-duration="{round(table['adviceOut'] + 0.4 - table['adviceIn'], 3):g}" data-track-index="2">
        <div class="chip" id="{x}-advice">
          <span class="chip__dot"><i class="d-ok"></i></span>
          <span class="chip__name"><span class="chip__ns">GVL_Bridge.</span>stTriage.eAdvice</span>
          <span class="chip__eq">=</span>
          <span class="chip__val"><b class="v-ok">{v['enum']}</b></span>
        </div>
      </div>
    </div>

    <!-- ======== right: the robot (recorded run) ======== -->
    <div class="fs-pane" id="{x}-right">
      <div class="fs-cam" data-layout-allow-overflow id="{x}-rcam">
{chr(10).join(robots)}
      </div>
      <div class="fs-ov clip" id="{x}-borderwrap" data-start="{table['border'][1] - 0.05:.3f}" data-duration="{round(table['border'][2] + 0.6 - table['border'][1], 3):g}" data-track-index="4">
        <div class="fs-alarm is-{lv}" id="{x}-border"></div>
      </div>
      <div class="fs-ov clip" id="{x}-rov" data-start="{table['fault'] - 0.05:.3f}" data-duration="{round(table['causeOut'] + 0.4 - table['fault'], 3):g}" data-track-index="5">
        <div class="chip" id="{x}-cause"{f' style="font-size: {v["chip_px"]}px"' if v.get("chip_px") else ""}>
          <span class="chip__dot"><i class="d-{lvl_bad}"></i><i class="d-ok"></i></span>
          <span class="chip__name"><span class="chip__ns">{ns}</span>{name}</span>
          <span class="chip__eq">=</span>
          <span class="chip__val"><b class="v-{lvl_bad}">{bad}</b><b class="v-ok">{good}</b></span>
        </div>
      </div>
      <!-- real time since the fault: the film cuts between operator steps, the clock shows every jump -->
      <div class="fs-ov clip" id="{x}-clockwrap" data-start="0" data-duration="{dur:g}" data-track-index="6">
        <div class="fs-clock" id="{x}-clock"><span class="fs-clock__k">fault</span><span class="fs-clock__v" id="{x}-clockv">+0.0 s</span></div>
      </div>
    </div>
  </div>

  <script>
    (() => {{
      // from the live run (tools/fault_variants.py): video times; segs = [video start, real time since the fault, length]
      const F = {json.dumps(table, separators=(",", ":"))};
      const X = "#{x}";
      const tl = gsap.timeline({{ paused: true }});
      const seen = new Set();
      function tw(target, from, to, at) {{
        const els = gsap.utils.toArray(target);
        const first = els.every((e) => !seen.has(e));
        els.forEach((e) => seen.add(e));
        tl.fromTo(els, from, Object.assign({{ immediateRender: first }}, to), at);
      }}
      function cam(pw, s, cx, cy) {{
        const hx = pw / 2 / s, hy = 540 / s;
        cx = Math.min(Math.max(cx, hx), 1920 - hx);
        cy = Math.min(Math.max(cy, hy), 1080 - hy);
        return {{ scale: s, x: pw / 2 - s * cx, y: 540 - s * cy, transformOrigin: "0px 0px" }};
      }}
      const H = (c) => cam({HMI_W}, ...F.cam[c]);
      const rect = (r) => ({{ attr: {{ x: r[0], y: r[1], width: r[2], height: r[3] }} }});

      // ---- HMI camera: cuts at segment starts, eased pans inside a segment ----
      let last = null;
      F.pans.forEach(([at, dur, c]) => {{
        tw(X + "-hcam", H(last || c), Object.assign(H(c), {{ duration: Math.max(dur, 0.01), ease: dur ? "power3.inOut" : "none" }}), at);
        last = c;
      }});

      // ---- the focus ring: glides between the controls, a short fill on each press ----
      let box = null;
      F.ring.forEach(([kind, at, b]) => {{
        if (kind === "in") {{
          tw(X + "-ring", Object.assign(rect(b), {{ opacity: 0, scale: 1.25, svgOrigin: `${{b[0] + b[2] / 2}} ${{b[1] + b[3] / 2}}` }}),
            Object.assign(rect(b), {{ opacity: 1, scale: 1, duration: 0.55, ease: "expo.out" }}), at);
          box = b;
        }} else if (kind === "glide" || kind === "set") {{
          tw(X + "-ring", rect(box), Object.assign(rect(b), kind === "set" ? {{ duration: 0.01, ease: "none" }} : {{ duration: 0.7, ease: "expo.out" }}), at);
          box = b;
        }} else {{
          tw(X + "-ring", {{ fillOpacity: 0 }}, {{ fillOpacity: 0.42, duration: 0.1, ease: "power1.out" }}, at);
          tw(X + "-ring", {{ fillOpacity: 0.42 }}, {{ fillOpacity: 0, duration: 0.45, ease: "power1.in" }}, at + 0.1);
        }}
      }});

      // ---- the AI advice, as the bridge writes it ----
      tw(X + "-advice", {{ opacity: 0, y: 18 }}, {{ opacity: 1, y: 0, duration: 0.7, ease: "expo.out" }}, F.adviceIn);
      tw(X + "-advice", {{ opacity: 1, y: 0 }}, {{ opacity: 0, y: -10, duration: 0.35, ease: "power2.in" }}, F.adviceOut);

      // ---- robot pane: static framing (the footage moves); framed in the alarm / warning colour while down ----
      const RB = cam({ROBOT_W}, 1.0, {ROBOT_WIN[0] + ROBOT_W / 2}, 540);   // the render agent's window, 1:1
      tw(X + "-rcam", RB, Object.assign({{}}, RB, {{ duration: 0.01 }}), 0);
      tw(X + "-border", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.15, ease: "power2.out" }}, F.border[1]);
      tw(X + "-border", {{ opacity: 1 }}, {{ opacity: 0, duration: 0.5, ease: "power1.inOut" }}, F.border[2]);
      // the cause, as the PLC sees it: bad on the fault, good once it is removed
      const c = X + "-cause";
      tw(c, {{ opacity: 0, y: 14 }}, {{ opacity: 1, y: 0, duration: 0.6, ease: "expo.out" }}, F.fault + 0.05);
      tw(c + " .v-ok", {{ yPercent: 100, opacity: 0 }}, {{ yPercent: 100, opacity: 0, duration: 0.01 }}, 0);
      tw(c + " .d-ok", {{ opacity: 0 }}, {{ opacity: 0, duration: 0.01 }}, 0);
      tw(c + " .chip__val > b:first-child", {{ yPercent: 0, opacity: 1 }}, {{ yPercent: -100, opacity: 0, duration: 0.3, ease: "power3.in" }}, F.fixed);
      tw(c + " .v-ok", {{ yPercent: 100, opacity: 0 }}, {{ yPercent: 0, opacity: 1, duration: 0.6, ease: "expo.out" }}, F.fixed + 0.12);
      tw(c + " .chip__dot > i:first-child", {{ opacity: 1 }}, {{ opacity: 0, duration: 0.2 }}, F.fixed + 0.1);
      tw(c + " .d-ok", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.2 }}, F.fixed + 0.1);
      tw(c, {{ opacity: 1, y: 0 }}, {{ opacity: 0, y: -10, duration: 0.35, ease: "power2.in" }}, F.causeOut);

      // ---- the real-time clock: video time -> seconds since the fault; it flashes at every cut ----
      const clock = document.getElementById("{x}-clockv"), seg = F.segs;
      const real = (t) => {{ let s = seg[0]; seg.forEach((g) => {{ if (t >= g[0]) s = g; }}); return s[1] + (t - s[0]); }};
      const fmt = (r) => (r < 0 ? "\\u2212" : "+") + Math.abs(r).toFixed(1) + " s";
      const pr = {{ t: 0 }};
      tl.fromTo(pr, {{ t: 0 }}, {{ t: F.dur, duration: F.dur, ease: "none", immediateRender: true,
        onUpdate: () => {{ clock.textContent = fmt(real(pr.t)); }} }}, 0);
      F.cuts.forEach((t) => {{
        tw(X + "-clock", {{ backgroundColor: "#d9ff5c" }}, {{ backgroundColor: "#d9ff5c", duration: 0.01 }}, t);
        tw(X + "-clock", {{ backgroundColor: "#d9ff5c" }}, {{ backgroundColor: "#faf9f5", duration: 0.6, ease: "power2.out" }}, t + 0.25);
      }});
      tw(X + "-clock", {{ backgroundColor: "#faf9f5" }}, {{ backgroundColor: "#faf9f5", duration: 0.01 }}, 0);

      window.__timelines["fault-scenario-{k}"] = tl;
    }})();
  </script>
</template>
"""


def main() -> None:
    head = (HERE / "tools" / "fault_head.html").read_text(encoding="utf-8")
    for k, v in VARIANTS.items():
        ops = json.loads((VIDEO / f"fault-scenario-{k}.ops.json").read_text(encoding="utf-8"))
        p = plan(k, v, ops)
        meta = CLIPS / f"fault-scenario-{k}" / "clip.json"
        clip_r0 = ops["fault_variants_E"]["fault"] - 4.0  # the robot clip starts 4 s before the fault
        if meta.exists():
            shot = next(iter(json.loads(meta.read_text(encoding="utf-8"))["shots"].values()))
            clip_r0 = shot["recording_range_s"][0] - p["s0"]
        (HERE / "compositions" / f"fault-scenario-{k}.html").write_text(html(k, v, p, head, clip_r0), encoding="utf-8")
        segs, E = p["segs"], p["E"]
        dur = round(sum(b - a for a, b in segs), 3)
        ct = lambda r: round(comp_time(segs, r), 3)  # noqa: E731
        state = [[0.0, "EXECUTE", "ok"]]
        # the twin recording has no cycles while the bridge is down: then the PLC's own states come from the
        # OPC UA monitor (eState_opcua), which kept polling
        fault_rec = p["s0"] + E["fault"]
        gap = any(a < fault_rec + 6 and b > fault_rec - 1 for a, b in ops.get("recording_gaps", []))
        for e in ops["eState_opcua" if gap else "eState_recording"]:
            r = e["t"] - p["s0"]
            if 0 < r < segs[-1][1]:
                state.append([ct(r), e["eState"], ABORT_STATES.get(e["eState"], "off")])
        advice = next((a for a in ops["advice"] if a["advice"] == v["enum"] and a["t"] > p["s0"]), None)
        timing = {
            "video": f"assets/video/fault-scenario-{k}.mp4", "duration_s": dur, "kind": ops["kind"],
            "events": [{"t": ct(E[s]), "event": s, "t_real": round(E[s] - E["fault"], 3)} for s in p["steps"]],
            "eState": state,
            "hmi_captures": [{"n": n, "from": ct(max(a, segs[0][0])), "to": ct(b)} for (n, a), (_, b) in
                             zip(p["caps"], p["caps"][1:] + [(None, segs[-1][1])])],
            "segments": [{"video_from": ct(a), "video_to": round(ct(a) + b - a, 3), "real_from": round(a - E["fault"], 3),
                          "real_to": round(b - E["fault"], 3)} for a, b in segs],
            "recovery_s": ops["recovery_s"],
            "advice": {"enum": v["enum"], "text": advice["text"] if advice else None,
                       "source": advice["source"] if advice else None,
                       "confidence": advice["confidence"] if advice else None},
            "status": "live run on the new HMI build",
            "note": "real time inside each segment, cuts between operator steps (real_from/real_to: seconds since the "
                    "fault); the film's clock shows the real time. Source: " + ops["recording"],
        }
        (VIDEO / f"fault-scenario-{k}.timing.json").write_text(json.dumps(timing, indent=2) + "\n", encoding="utf-8")
        print(k, dur, "s, segments", [(round(a, 2), round(b, 2)) for a, b in segs], "clip r0", round(clip_r0, 3))


if __name__ == "__main__":
    main()
