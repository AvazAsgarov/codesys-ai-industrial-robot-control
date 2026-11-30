# 10. Operator HMI: native CODESYS visualization generated from screen descriptions

- **Status:** Accepted
- **Date:** 2026-11-25, updated 2026-11-29 (four pages, login in ST), 2026-11-30 (Engineer rights)

## Context

The operator HMI (spec §9) must run with the application (TargetVisu and WebVisu), follow ISA-101
(neutral greys, colour only for abnormal states and alarms) and ISA-18.2 alarm priorities, and
be testable. The course grades the PLC code, so the HMI's behaviour should live in Structured
Text that the simulation tests can reach, not in element properties of the visualization.

## Decision

- **Two thin PLC blocks carry the HMI's logic.** `FB_HmiPanel` turns the panel's buttons
  (`GVL_HmiPanel`, rising edge, cleared after one cycle, Abort > Stop > Clear > Reset > Suspend >
  Unsuspend > Start) and the mode selector (applied only when it changes) into the cell's commands
  (`GVL_Hmi`). `FB_HmiView` prepares everything the screens show (`GVL_HmiView`: state, mode and
  pick-step texts, state groups, alarm rows, equipment signals, counters). The screens contain no
  logic; `tests/plc/hmi.json` drives the panel variables in simulation.
- **Screens are described, then generated.** `hmi/build_screens.py` writes the screen
  descriptions (Overview, Robot, Alarms, System; 1920x1080, 12x8 grid, accent `#2F5D8A`), the CODESYS
  HMI tool stores them (`plc/RobotCell.hmi.json`) and exports them as native visualizations
  `Visu_*` with a generated `PRG_HMI_*` each in `VISU_TASK`. Generated objects are not edited by
  hand: change the description and export again.
- **Alarm rows are lamps on `GVL_HmiView.axAlarm[]`** (lit while the alarm is active or
  unacknowledged), grouped in one card per priority (P1 critical, P2 error, P3 warning). `FB_AlarmHandler` stays the single alarm source; acknowledge goes through the
  panel. The tool's rows on CODESYS alarm management were tried and dropped: their generated code
  does not build on SP22 Patch 4 (`__Alm__GVL.g_inst` is not generated).
- **The PLC protects the machine, not the screen.** Mode changes are accepted only in Stopped,
  Idle or Aborted; jog acts only in Manual mode and Execute; Clear only leaves Aborted once the
  condition is gone; Abort must be reachable by everyone.
- **Login and roles live in Structured Text (since 2026-11-29).** The System page has a role
  selector (Operator, Maintenance, Engineer), an on-screen PIN keypad (WebVisu cannot type into a
  set-point field) and Log in / Log out. `FB_HmiAccess`
  checks the PIN (`GVL_Config.*_PIN`, classroom demo values), logs out after
  `GVL_Config.tAutoLogout` (10 min) without activity and reports refusals (`sDenied`, shown in the
  top bar for 5 s). `FB_HmiPanel` applies the rights as a three-step hierarchy, each role with
  the rights of the ones below it: Stop and Abort for everyone (safety); Reset, Start, Suspend,
  Unsuspend and Acknowledge for Operator and up; Clear, mode, jog, speed override and emptying
  the full bins for Maintenance and up; recipe apply (the process parameters) and shift reset for
  Engineer only.
  `FB_HmiPanel` reports them as `xMayOperate`, `xMayMaintain` and `xMayEngineer` (also in
  `GVL_HmiView`); a refused command names the role it needs (`Maintenance login needed`,
  `Engineer login needed`). This replaces the visualization's own user groups, which the SP22
  export cannot attach per button and which `tests/plc/*.json` could not test. Jog buttons only act
  once all of them were released after the login, so a button stuck from a lost web client never
  moves the robot on its own.
- **The four pages:** Overview (the line, bin counters, OEE, parts per minute, camera class, AI
  quality, safety, Suspend / Unsuspend), Robot (the joint positions the twin measures, with the PLC's setpoint as the
  bar's marker; jog, robot status with the twin connection, speed override, largest following
  error of the last minute, belt speed), Alarms (P1/P2/P3 lamps; the alarm advice and who gave it:
  THX-02 with its confidence, or the bridge's rule; Acknowledge / Clear / Abort / Empty full
  bins) and System (login with the rights of each role, recipes, shift reset with the parts of the
  shift). The frame's bottom bar holds only Reset, Start, Stop and the mode (the HMI toolkit's
  frame has no other buttons), so Suspend and Unsuspend sit on the Overview; Suspend is refused
  outside Execute and Unsuspend outside Suspended, with the reason. `FB_ProductionStats` computes
  the counts and OEE (availability x performance x quality since the last shift reset).
- **Emptying a full bin (since 2026-11-30).** A full bin suspends the cell. "Empty full bins"
  (Alarms page, Maintenance and up) empties every bin whose full sensor is on: `FB_Bin.Empty`
  restarts its count (the Overview counter; the production statistics keep their totals) and
  raises its counter in `GVL_Bridge.audiBinEmptySeq`. The bridge empties that bin in the twin,
  the full sensor clears and the cell unsuspends by itself. Without a full bin the button is
  refused (`No bin is full`).

## Consequences

- No time stamps or alarm history on the screens (the PLC keeps the newest alarm and the
  bridge logs every state change); a later phase can add an ST alarm history.
- The spec's eight screens (spec §9.2: Overview, Robot, Vision & AI, Alarms, Trends, Recipes,
  Production, System) became the four pages above. Prepared in `GVL_HmiView` / `GVL_HmiPanel` but
  on no page: the newest alarm text, the OEE factors, the counts per quality, the vision confidence
  and pose, the AI decision probability and counters, whether the alarm advice came from THX-02 or
  the rule (`xTriageAi`), and the Suspend, Unsuspend and shift-reset buttons. The top-right
  "Login" button of the generated frame is CODESYS's own user management, unused in this build.
- The mode selector shows the requested mode; the actual mode is in the top bar (`sMode`).
- The jog buttons write `GVL_HmiPanel.axJogPlus/Minus` while pressed; `FB_HmiPanel` passes them on
  for Maintenance and Engineer, and `FB_SortingCell` only jogs in Manual mode and Execute
  (`manual_jog_only_in_manual`); `GVL_HmiView.xJogPermitted` shows it.
- PINs are fixed constants for a classroom demo, not a security measure; a real plant would use
  the controller's user management or a badge reader.
