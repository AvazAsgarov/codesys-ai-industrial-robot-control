# Paused: fix/flaky-plc-tests (WIP note, delete with .wip/ before the PR)

Paused for the owner's presentation (2026-11-30). There is no PLC or spec change yet. No
simulation is running. The CODESYS MCP session has `C:\dev\airc-flaky\plc\RobotCell.project`
open (not locked, compiles, the simulation starts).

## Tools

- `C:\dev\tools\airc-flaky-wip\run_specs.py` (outside the repo, so the linters do not check it) runs spec files N times, each run on a fresh simulation (`sim.stop`, then
  `sim.start {run}`). It uses the same steps as the toolkit's `codesys_sim_test`. It talks to the
  watcher of the MCP session through its file queue (`<session>/requests` and `results`). Do not
  call the MCP tool while it runs. With the env var `DIAG=name1,name2` it reads these names at
  the first failing step of a case. Usage:
  `python C:\dev\tools\airc-flaky-wip\run_specs.py <session dir> <log.jsonl> <N> tests/plc/hmi_access.json`.
  The session dir is shown by `codesys_status`: currently
  `C:\dev\tools\codesys-mcp-sessions\2026-11-30T00-10-20-304Z-29836-0551f7`.
  A fresh start takes about 10 s. One run of hmi_access takes 138 s.
- Smoke-checked: types 1/1 and recipes 2/2.

## Verified so far

- Baseline hmi_access on the unchanged code: 1 run, 12/12 (`.wip/baseline_hmi_access.jsonl`).
  It was stopped by the pause; 9 runs are still to do.

## Findings (code reading)

1. **hmi_access, main suspect:** `FB_HmiPanel` reads each button through an `R_TRIG` at the top of
   the FB and clears it unconditionally at its end. A write that lands between the read and the
   clear is lost. The writer can be the IDE online write, OPC UA, or the WebVisu "tap" buttons in
   VISU_TASK. Second window: a TRUE that arrives between one cycle's clear and the next `R_TRIG`
   call is not an edge, because the R_TRIG memory is still TRUE. That second window is
   deterministic with exact cycles: write `xRecipeApply` with select 1, run 1 cycle, write it
   again with select 0, run 1 cycle. The second apply is lost on today's code, so this is the
   failing test to write first.
   `PRG_Main` already uses the safe pattern for `GVL_Hmi` (snapshot, then clear only the value it
   saw).
2. **The recipe select and apply race:** the toolkit writes all names of a step in one
   `write_prepared_values`, in sorted order. That may not be atomic with respect to a MainTask
   cycle. Not yet measured. If it is not atomic, the spec should write the select and the apply in
   separate steps (as the HMI does).
3. **cell / bridge_loss_aborts_cell:** the stall (`xBridgeStallOnTransfer`) starts only when
   `ePickStep = MoveToBin`. The failure had AxisGroupError newest, the vacuum already off and no
   part in Quarantine after the restart. That fits a robot fault (AxisGroupError) *before*
   MoveToBin, during Approach or Descend before the grip. Then the stall never starts, BridgeLost
   is never raised, and the abort comes from AxisGroupError: the ordering is right, the case's
   precondition was not met. Still to find: the SMC error behind it (`fbRobot.eSmcError`).
   A second weakness: FeedbackStale and BridgeLost both time out 500 ms after the stall
   (`GVL_Params.tFeedbackTimeout`, `FB_BridgeWatchdog.tTimeout`). BridgeLost is newest only
   because `fbWatchdog` runs after `fbMon` in the same cycle; a 1 ms TIME() step between the two
   TONs could make FeedbackStale newest.

## Next steps (in order)

1. Finish the baseline: `C:\dev\tools\airc-flaky-wip\run_specs.py ... 9 tests/plc/hmi_access.json`, then count the failures.
2. Probe where an online write lands in the cycle. Add a temporary `PRG_TestWriteProbe` to
   `PRG_Tests`: read `xFlag` at the start, run a busy loop of about 1-2 ms, read it again, count
   `xFlag` seen only at the end. Then clear it. Write `xFlag` 100 times. Check a two-variable
   write the same way (a value plus a flag). Remove the probe afterwards.
3. Add the failing case (point 1 of the findings) to `tests/plc/hmi_access.json` or `hmi.json`,
   run it, and see it fail. Then fix `FB_HmiPanel`: copy each button once per cycle, act on the
   copy, and clear a button only if the copy was TRUE (no `R_TRIG`). Update the header comment.
   Re-export `plc/src` (`export_sources dir=C:\dev\airc-flaky\plc\src`).
4. cell: run `bridge_loss_aborts_cell` repeatedly with
   `DIAG=PRG_Main.fbCell.fbRobot.eSmcError,PRG_Main.fbCell.ePickStep,PRG_TestCell.xBridgeStall,PRG_Main.fbCell.fbAlarms.aAlarms[3].tRaised,PRG_Main.fbCell.fbAlarms.aAlarms[4].tRaised,PRG_Main.fbCell.fbAlarms.aAlarms[8].tRaised`.
   Find the AxisGroupError cause, then fix the cause or the case. Possibly also order BridgeLost
   and FeedbackStale deterministically.
5. Run hmi_access and cell 10 times each, all green, then the full suite once on fresh
   simulations. Update `docs/verification.md` (and the case counts in `docs/architecture/plc.md`
   and `CHANGELOG.md`). Delete `PAUSED.md` and `.wip/`. Then the PR, CI, squash-merge, and delete
   the branch and the worktree. A soft-PLC deploy is needed afterwards (the owner schedules it).
