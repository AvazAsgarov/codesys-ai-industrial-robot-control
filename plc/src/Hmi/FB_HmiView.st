(*
    FB_HmiView
    Purpose : Prepares the display data of the visualization (GVL_HmiView): state and mode texts,
              state groups for the machine bar, alarm rows (active or unacknowledged, and the
              condition itself), newest alarm text, equipment signals, the logged-in user and
              refused commands, production statistics, the active recipe, the last vision
              answer, the last AI quality decision and the alarm triage advice with its source
              (THX-02 with its confidence, or the bridge's rule).
    In/Out  : Cell - the sorting cell; Panel - the operator panel; Stats - production statistics
              (all read only)
    Outputs : GVL_HmiView
    Triage  : the advice is shown only while the alarm it answers is pending (active or not yet
              acknowledged); an unknown alarm id is ignored. When that alarm stops being pending
              the advice is consumed (set to None), so a recurrence of the alarm shows nothing
              until the bridge sends new advice.
*)
FUNCTION_BLOCK FB_HmiView
VAR_IN_OUT
    Cell : FB_SortingCell;
    Panel : FB_HmiPanel;
    Stats : FB_ProductionStats;
END_VAR
VAR
    i : INT;
    stAlarm : ST_Alarm;
    stTriageAlarm : ST_Alarm;
    iTriageRow : INT;           // ALARM_ROWS index of the triaged alarm, 0 = unknown id
    xTriagePending : BOOL;
    xTriageWasPending : BOOL;
END_VAR
VAR CONSTANT
    BELT_RUNNING_MM_S : LREAL := 1.0;  // the belt counts as running above this speed
    // HMI row i shows alarm ALARM_ROWS[i] (E_AlarmId is strict: no integer arithmetic on it)
    ALARM_ROWS : ARRAY[1..16] OF E_AlarmId := [
        E_AlarmId.EStop, E_AlarmId.DoorOpen, E_AlarmId.BridgeLost, E_AlarmId.AxisGroupError,
        E_AlarmId.ConveyorError, E_AlarmId.FollowingErrorWarn, E_AlarmId.FollowingErrorFault,
        E_AlarmId.FeedbackStale, E_AlarmId.VacuumNoGrip, E_AlarmId.VacuumLost,
        E_AlarmId.PartMissed, E_AlarmId.BinFull, E_AlarmId.VisionMissing,
        E_AlarmId.DecisionFallback, E_AlarmId.LowConfidence, E_AlarmId.QueueOverflow];
    TRIAGE_ROWS : ARRAY[1..8] OF E_TriageAdvice := [
        E_TriageAdvice.ReleaseEStop, E_TriageAdvice.CloseDoor, E_TriageAdvice.CheckBridge,
        E_TriageAdvice.EmptyBin, E_TriageAdvice.CheckGripper, E_TriageAdvice.CheckVision,
        E_TriageAdvice.CheckRobot, E_TriageAdvice.CallMaintenance];
END_VAR

CASE Cell.eState OF
    E_PackMLState.Clearing: GVL_HmiView.sState := 'Clearing';
    E_PackMLState.Stopped: GVL_HmiView.sState := 'Stopped';
    E_PackMLState.Starting: GVL_HmiView.sState := 'Starting';
    E_PackMLState.Idle: GVL_HmiView.sState := 'Idle';
    E_PackMLState.Suspended: GVL_HmiView.sState := 'Suspended';
    E_PackMLState.Execute: GVL_HmiView.sState := 'Execute';
    E_PackMLState.Stopping: GVL_HmiView.sState := 'Stopping';
    E_PackMLState.Aborting: GVL_HmiView.sState := 'Aborting';
    E_PackMLState.Aborted: GVL_HmiView.sState := 'Aborted';
    E_PackMLState.Holding: GVL_HmiView.sState := 'Holding';
    E_PackMLState.Held: GVL_HmiView.sState := 'Held';
    E_PackMLState.Unholding: GVL_HmiView.sState := 'Unholding';
    E_PackMLState.Suspending: GVL_HmiView.sState := 'Suspending';
    E_PackMLState.Unsuspending: GVL_HmiView.sState := 'Unsuspending';
    E_PackMLState.Resetting: GVL_HmiView.sState := 'Resetting';
    E_PackMLState.Completing: GVL_HmiView.sState := 'Completing';
    E_PackMLState.Complete: GVL_HmiView.sState := 'Complete';
ELSE
    GVL_HmiView.sState := 'Undefined';
END_CASE
CASE Cell.eMode OF
    E_PackMLMode.Production: GVL_HmiView.sMode := 'Production';
    E_PackMLMode.Maintenance: GVL_HmiView.sMode := 'Maintenance';
    E_PackMLMode.Manual: GVL_HmiView.sMode := 'Manual';
END_CASE
CASE Cell.ePickStep OF
    E_PickStep.Idle: GVL_HmiView.sPickStep := 'Idle';
    E_PickStep.MoveHome: GVL_HmiView.sPickStep := 'Moving home';
    E_PickStep.MoveReady: GVL_HmiView.sPickStep := 'Moving to ready';
    E_PickStep.WaitPart: GVL_HmiView.sPickStep := 'Waiting for a part';
    E_PickStep.StartTracking: GVL_HmiView.sPickStep := 'Tracking the belt';
    E_PickStep.Approach: GVL_HmiView.sPickStep := 'Approaching';
    E_PickStep.Descend: GVL_HmiView.sPickStep := 'Descending';
    E_PickStep.Grip: GVL_HmiView.sPickStep := 'Gripping';
    E_PickStep.Lift: GVL_HmiView.sPickStep := 'Lifting';
    E_PickStep.MoveToBin: GVL_HmiView.sPickStep := 'Moving to bin';
    E_PickStep.Release: GVL_HmiView.sPickStep := 'Releasing';
    E_PickStep.Retract: GVL_HmiView.sPickStep := 'Retracting';
    E_PickStep.Aborting: GVL_HmiView.sPickStep := 'Stopping';
    E_PickStep.Aborted: GVL_HmiView.sPickStep := 'Stopped (abort)';
    E_PickStep.Error: GVL_HmiView.sPickStep := 'Error';
    E_PickStep.RecoverLift: GVL_HmiView.sPickStep := 'Recovering';
END_CASE

GVL_HmiView.xExecute := Cell.eState = E_PackMLState.Execute;
GVL_HmiView.xStopped := Cell.eState = E_PackMLState.Stopped OR Cell.eState = E_PackMLState.Complete;
GVL_HmiView.xIdle := Cell.eState = E_PackMLState.Idle;
GVL_HmiView.xAborted := Cell.eState = E_PackMLState.Aborted OR Cell.eState = E_PackMLState.Aborting;
GVL_HmiView.xHeld := Cell.eState = E_PackMLState.Held OR Cell.eState = E_PackMLState.Suspended
                     OR Cell.eState = E_PackMLState.Holding OR Cell.eState = E_PackMLState.Suspending;
GVL_HmiView.xActing := Cell.eState = E_PackMLState.Resetting OR Cell.eState = E_PackMLState.Starting
                       OR Cell.eState = E_PackMLState.Stopping OR Cell.eState = E_PackMLState.Clearing
                       OR Cell.eState = E_PackMLState.Unholding OR Cell.eState = E_PackMLState.Unsuspending
                       OR Cell.eState = E_PackMLState.Completing;
GVL_HmiView.xManual := Cell.eMode = E_PackMLMode.Manual;
GVL_HmiView.xJogPermitted := GVL_HmiView.xManual AND GVL_HmiView.xExecute AND Panel.xMayMaintain;

// alarms
GVL_HmiView.xAnyAlarm := FALSE;
FOR i := 1 TO 16 DO
    stAlarm := Cell.AlarmState(ALARM_ROWS[i]);
    GVL_HmiView.axAlarmActive[i] := stAlarm.xActive;
    GVL_HmiView.axAlarm[i] := stAlarm.xActive OR NOT stAlarm.xAcked;
    GVL_HmiView.xAnyAlarm := GVL_HmiView.xAnyAlarm OR GVL_HmiView.axAlarm[i];
END_FOR
IF GVL_HmiView.xAnyAlarm THEN
    GVL_HmiView.sNewestAlarm := GVL_AlarmDefs.aDefs[Cell.eNewestAlarm].sText;
ELSE
    GVL_HmiView.sNewestAlarm := 'No alarm';
END_IF

// equipment
GVL_HmiView.uiPlaced := Cell.PlacedCount();
GVL_HmiView.xBeltRunning := ABS(Cell.lrBeltVel) > BELT_RUNNING_MM_S;
GVL_HmiView.xRobotMoving := Cell.RobotMoving();
GVL_HmiView.xAnyBinFull := Cell.AnyBinFull();

// user and access
GVL_HmiView.xLoggedOut := Panel.eRole = E_UserRole.None;
GVL_HmiView.xRoleOperator := Panel.eRole = E_UserRole.Operator;
GVL_HmiView.xRoleMaintenance := Panel.eRole = E_UserRole.Maintenance;
GVL_HmiView.xRoleEngineer := Panel.eRole = E_UserRole.Engineer;
GVL_HmiView.xMayOperate := Panel.xMayOperate;
GVL_HmiView.xMayMaintain := Panel.xMayMaintain;
GVL_HmiView.xMayEngineer := Panel.xMayEngineer;
CASE Panel.eRole OF
    E_UserRole.None: GVL_HmiView.sUser := 'Not logged in';
    E_UserRole.Operator: GVL_HmiView.sUser := 'Operator';
    E_UserRole.Maintenance: GVL_HmiView.sUser := 'Maintenance';
    E_UserRole.Engineer: GVL_HmiView.sUser := 'Engineer';
END_CASE
GVL_HmiView.sDenied := Panel.sDenied;
GVL_HmiView.xDenied := Panel.sDenied <> '';

// production
GVL_HmiView.uiGood := Stats.uiGood;
GVL_HmiView.uiRework := Stats.uiRework;
GVL_HmiView.uiScrap := Stats.uiScrap;
GVL_HmiView.uiQuarantine := Stats.uiQuarantine;
GVL_HmiView.uiTotal := Stats.uiTotal;
GVL_HmiView.rPartsPerMin := Stats.rPartsPerMin;
GVL_HmiView.rAvailabilityPct := Stats.rAvailability * 100.0;
GVL_HmiView.rPerformancePct := Stats.rPerformance * 100.0;
GVL_HmiView.rQualityPct := Stats.rQuality * 100.0;
GVL_HmiView.rOeePct := Stats.rOee * 100.0;
GVL_HmiView.rExecuteMin := Stats.rExecuteMin;
GVL_HmiView.auiPpmHistory := Stats.auiPpmHistory;
GVL_HmiView.arFollowErrHistory := Stats.arFollowErrHistory;

// recipe and the parameters it sets
GVL_HmiView.axRecipe[0] := Panel.iActiveRecipe = 0;
GVL_HmiView.axRecipe[1] := Panel.iActiveRecipe = 1;
GVL_HmiView.sRecipe := GVL_Recipe_Cell.asNames[LIMIT(0, Panel.iActiveRecipe, 1)];
GVL_HmiView.rBeltSpeed := LREAL_TO_REAL(GVL_Params.lrBeltSpeed);
GVL_HmiView.rLinVelocity := LREAL_TO_REAL(GVL_Params.lrLinVelocity);
GVL_HmiView.rConfidenceThresholdPct := GVL_Params.rConfidenceThreshold * 100.0;
GVL_HmiView.rDecisionDeadlineMs := TIME_TO_REAL(GVL_Params.tDecisionDeadline);

// vision: the last answer of the camera service
GVL_HmiView.xVisionValid := GVL_Bridge.stVision.xValid;
FOR i := 0 TO 2 DO
    GVL_HmiView.axVisionClass[i] := GVL_Bridge.stVision.xValid AND USINT_TO_INT(GVL_Bridge.stVision.usiClass) = i;
END_FOR
GVL_HmiView.rVisionConfPct := GVL_Bridge.stVision.rConfidence * 100.0;
GVL_HmiView.rVisionX := LREAL_TO_REAL(GVL_Bridge.stVision.lrX);
GVL_HmiView.rVisionY := LREAL_TO_REAL(GVL_Bridge.stVision.lrY);
GVL_HmiView.rVisionTheta := LREAL_TO_REAL(GVL_Bridge.stVision.lrTheta);

// AI quality decision: the last message and who decided
GVL_HmiView.xDecisionActive := GVL_Bridge.xDecisionActive;
GVL_HmiView.axDecisionQuality[1] := GVL_Bridge.stDecision.udiSeq > 0 AND GVL_Bridge.stDecision.eQuality = E_Quality.Ok;
GVL_HmiView.axDecisionQuality[2] := GVL_Bridge.stDecision.udiSeq > 0 AND GVL_Bridge.stDecision.eQuality = E_Quality.Rework;
GVL_HmiView.axDecisionQuality[3] := GVL_Bridge.stDecision.udiSeq > 0 AND GVL_Bridge.stDecision.eQuality = E_Quality.Scrap;
GVL_HmiView.rDecisionProbPct := GVL_Bridge.stDecision.rQualityProb * 100.0;
GVL_HmiView.udiAiDecisions := Cell.AiDecisions();
GVL_HmiView.udiFallbacks := Cell.Fallbacks();

// alarm triage: advisory, shown while its alarm is pending (the id comes over OPC UA: look it
// up instead of indexing with it)
iTriageRow := 0;
FOR i := 1 TO 16 DO
    IF ALARM_ROWS[i] = GVL_Bridge.stTriage.eAlarm THEN
        iTriageRow := i;
    END_IF
END_FOR
xTriagePending := FALSE;
IF iTriageRow > 0 THEN
    stTriageAlarm := Cell.AlarmState(ALARM_ROWS[iTriageRow]);
    xTriagePending := stTriageAlarm.xActive OR NOT stTriageAlarm.xAcked;
END_IF
IF xTriageWasPending AND NOT xTriagePending THEN
    GVL_Bridge.stTriage.eAdvice := E_TriageAdvice.None;    // episode over: consume the advice
END_IF
xTriageWasPending := xTriagePending;
GVL_HmiView.xTriageValid := xTriagePending AND GVL_Bridge.stTriage.eAdvice <> E_TriageAdvice.None;
FOR i := 1 TO 8 DO
    GVL_HmiView.axTriage[i] := GVL_HmiView.xTriageValid AND GVL_Bridge.stTriage.eAdvice = TRIAGE_ROWS[i];
END_FOR
GVL_HmiView.xTriageAi := GVL_HmiView.xTriageValid AND GVL_Bridge.stTriage.xAi;
GVL_HmiView.xTriageRule := GVL_HmiView.xTriageValid AND NOT GVL_Bridge.stTriage.xAi;
IF GVL_HmiView.xTriageAi THEN
    GVL_HmiView.rTriageConfPct := GVL_Bridge.stTriage.rConfidence * 100.0;
ELSE
    GVL_HmiView.rTriageConfPct := 0;                       // the rule's advice has no confidence
END_IF
IF GVL_HmiView.xTriageValid THEN
    GVL_HmiView.sTriageAlarm := GVL_AlarmDefs.aDefs[ALARM_ROWS[iTriageRow]].sText;
ELSE
    GVL_HmiView.sTriageAlarm := 'No alarm to advise on';
END_IF
