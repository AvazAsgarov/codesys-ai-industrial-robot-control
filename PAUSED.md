# Paused: fix/flaky-plc-tests (WIP note, remove before the PR)

State on 2026-11-30: investigation only, no PLC or spec change yet. No simulation was started.
The CODESYS MCP session has `C:\dev\airc-flaky\plc\RobotCell.project` open (not locked).

## Findings so far (code reading, not yet confirmed by a run)

- `hmi_access` lost commands. Main hypothesis: a lost-update race in `FB_HmiPanel`. Each button
  is read through an `R_TRIG` at the top of the FB and cleared unconditionally at its end
  (`GVL_HmiPanel.xStop := FALSE` and so on). A write that lands between the read and the clear is
  lost. The writer can be the IDE online write (test), OPC UA, or the WebVisu in VISU_TASK
  (100 ms, can run on another core). `PRG_Main` already uses the safe pattern for `GVL_Hmi`
  (snapshot, then clear only the value it saw), but `FB_HmiPanel` does not. There is a second
  window: a TRUE written between one cycle's clear and the next `R_TRIG` call is missed while the
  `R_TRIG` memory is still TRUE.
- The recipe failure has a second possible cause: `iRecipeSelect` and `xRecipeApply` are written
  in one `write_prepared_values`, and that write may not be atomic with respect to a MainTask
  cycle. Then the apply would use the old selection (HighSpeed again, belt stays at 200 mm/s).
  Not yet distinguished from the race.
- Toolkit facts (`@codesys/mcp-toolkit` 2.12.3, `watcher/mcp_sim.py`): `sim.write` queues every
  name (sorted) with `set_prepared_value`, then calls one `write_prepared_values`. `codesys_sim_test`
  takes the cases inline only (no file argument).
- HMI buttons are `tap` (TRUE while pressed) in the native visu (`hmi/build_screens.py`, toolkit
  `hmi/native.js`). The same race can therefore lose a real operator press.
- `cell` / `bridge_loss_aborts_cell`: not investigated yet.

## Next steps

1. Run `hmi_access.json` 10 times on the current code and count failures (baseline).
2. Confirm where in the cycle an online write lands. Use a temporary probe that reads a flag at
   the start and at the end of a MainTask cycle with a busy wait between them.
3. Write a PLC case that loses a command deterministically, then fix `FB_HmiPanel`: act on a
   snapshot of each button and clear a button only if this cycle saw it TRUE. Do not use an
   `R_TRIG` there.
4. Investigate the alarm ordering in `bridge_loss_aborts_cell` (BridgeLost vs AxisGroupError).
5. Run each file 10 times, then the full suite once, update `docs/verification.md`. Then open the
   PR, merge it, and clean up the branch and the worktree. Delete this file before the PR.

GitHub was briefly unreachable (DNS) at the start; it was reachable again later.
