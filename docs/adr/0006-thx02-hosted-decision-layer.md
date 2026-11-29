# 6. THX-02 as a supervisory decision layer via its hosted API

- **Status:** Accepted
- **Date:** 2026-11-23

## Context

The cell sorts parts by type and quality. Quality disposition (ok / rework / scrap) and an
identification reliability check need judgement beyond a detector's class label. THX-02
(HAL-X AI) is a decision model that answers typed questions (`choice`, `noul`, `score`) over
text and images with calibrated probabilities. Its hosted API is free without a key at
60 decisions per minute per IP.

## Decision

Use THX-02 through its hosted API as a supervisory layer that never commands motion. One
request per part carries both questions. A per-part deadline (default 2.5 s) and a rule-based
fallback keep the PLC independent of the API. Every request and response is recorded so paper
results can be recomputed without calling the API. A local mode (`thx02[local]`) stays optional.

## Throughput and fallback

- The free tier counts every question, so one part (quality + identification) costs two
  decisions. The client-side token bucket allows 50 decisions per minute (burst 2), i.e.
  25 parts per minute, under the 60 per minute per IP the API allows. The cell's target of
  about 25 parts per minute therefore uses the whole budget; a faster supply, a 429 or a
  `Retry-After` longer than 1 s makes parts fall back instead of queueing past their deadline.
- The bridge runner asks in a worker thread with its own event loop and polls the answers each
  20 ms cycle, so a slow or stuck API never delays the cycle. The budget per part is the PLC's
  deadline (`tDecisionDeadline`, 2.5 s) minus the time since the capture.
- Fallback decisions are never written to the PLC: `ST_DecisionMsg` has no source field and the
  PLC marks every decision it accepts as AI. A part without an AI answer is decided by the PLC's
  own rule when its deadline passes (quality unknown, class bin, low confidence to Quarantine;
  alarm `DecisionFallback`), so the fallback is visible on the HMI and in the alarm log.
- The bridge writes `xDecisionActive` TRUE every cycle while a decision service is configured
  (`airc run --decision thx02|replay:<path>`). With it FALSE (`--decision off`, or after the
  run) the PLC decides each part by its rule as soon as vision has identified it, without the
  2.5 s wait and without a `DecisionFallback` alarm.
- An AI decision is also dropped if it arrives for a part that has already reached the pick
  window (PE2) or for a part id the runner did not ask about; the run report counts these.

## Alarm triage

When the cell stops on an alarm, THX-02 suggests the corrective action the operator should
take first. The advice is **advisory only**: the bridge writes it to `GVL_Bridge.stTriage`
(`ST_TriageMsg`: `udiSeq`, `eAlarm`, `eAdvice : E_TriageAdvice`, `rConfidence`, `xAi`), and the
PLC only shows it on the HMI. It never changes a state, a command or an interlock.

- **Differs from spec 7.2**: the spec planned a triage on demand (alarm selected on the HMI)
  with a `choice` plus a `score` severity. It is asked automatically when the cell stops, so the
  advice is already there when the operator opens the Alarms page, and without the score: the
  alarm class already gives the severity, and one question costs one decision.
- **Trigger** (in the runner, which reads the alarm summary `eNewestAlarm`, `xAlarmError`,
  `xAlarmCritical` with the other outputs in every cycle's single read): the cell leaves Execute
  to Aborting, Aborted, Stopping, Stopped, Suspending or Suspended with an Error or Critical
  alarm active (or suspended, as a full bin does), or a new Error/Critical alarm appears. One
  triage per alarm episode: again only when the newest alarm changes or after the cell has been
  back in Execute with no Error/Critical alarm. A warning that keeps the cell running, or an
  operator Stop, is not triaged.
- **Request**: one text-only `POST /v1/decide` (no image) whose `state` is the cell context as
  JSON (alarm id, name, class and text; PackML state and mode; pick step; the last state and
  alarm changes with relative times; the worst joint and its following error; the bridge gap
  against the PLC's 500 ms watchdog and the reconnect count) and one `choice` question `advice`
  over the eight actions with short criteria (`airc.decision.triage.ADVICE_CRITERIA`).
- **Budget**: one question is one decision of the free tier, taken from the same client-side
  token bucket as the part decisions (50 per minute). A triage happens while the cell stands,
  when no parts are being decided, so it practically never waits.
- **Thread**: the decision worker runs it in its thread and event loop (`submit_triage`,
  `poll_triage`), so the 20 ms cycle never waits.
- **Fallback**: the bridge's rule mapping (EStop -> ReleaseEStop, DoorOpen -> CloseDoor,
  BridgeLost/FeedbackStale -> CheckBridge, BinFull -> EmptyBin, VacuumNoGrip/VacuumLost ->
  CheckGripper, VisionMissing/LowConfidence -> CheckVision, AxisGroupError/FollowingError* ->
  CheckRobot, others -> CallMaintenance) with `xAi` FALSE and `rConfidence` 1.0, written when
  the decision service is off (`--decision off`), fails, or does not answer within
  `decision.triage_deadline_s` (3 s; the runner stops waiting 0.5 s later even if the worker is
  stuck). A late AI answer is then dropped, so each episode gets exactly one advice and the HMI
  always shows one.
- **Record and replay**: every triage exchange goes to the run's JSONL recording with
  `"kind": "triage"` and the alarm id in `part_id`. `--decision replay:<file>` answers triages
  from the same file: by request hash, else by alarm id (the event times differ between runs).
- **Old PLC application**: if the PLC has no `stTriage` yet, the write fails per node
  (`UnknownTagError`, not a lost connection); the runner logs it once and stops writing triage.
- **Live check** (`tools/triage_live_check.py`, 13 synthetic contexts, one per alarm type,
  `experiments/results/triage_thx02.json`): THX-02 chose the rule's action for 12 of 13 alarms
  (probability 0.93-1.00, about 140 ms per call). For `QueueOverflow` ("Part queue full") it
  chose EmptyBin (0.59) over CallMaintenance (0.40), reading "queue full" as a full bin.

## Consequences

- At most 30 parts per minute within the free tier (two decisions per part); the client limit
  is 25 parts per minute (see above).
- The hosted model is not version-pinned; the paper states the API date range.
- Part images (simulation renders) are sent to an external service; no personal data is involved.
