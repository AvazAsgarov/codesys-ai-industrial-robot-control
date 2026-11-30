(*
    FB_HmiPanel
    Purpose : Turns the operator panel (GVL_HmiPanel) into the cell's commands (GVL_Hmi) when the
              logged-in role allows it (FB_HmiAccess). A button acts on its rising edge and is
              cleared, so a held or stuck button cannot repeat a command; the PackML state
              machine still rejects commands that are not allowed in the current state.
    Rights  : each role has the rights of the ones below it. Everyone: Stop, Abort (safety).
              Operator: + Reset, Start, Suspend, Unsuspend, Acknowledge. Maintenance: + Clear,
              mode, jog, speed override, empty full bins. Engineer: + recipe apply (process
              parameters), shift reset. A refused command sets sDenied with the reason.
    Jog     : the panel's jog buttons act only after all of them were released once since the
              login, so a button stuck from a lost web client never moves the robot by itself;
              a press counts as activity, a held button does not keep the session alive.
    Modes   : iModeSelect 1 Production, 2 Maintenance, 3 Manual; requested only in Stopped, Idle
              or Aborted; the selector always shows GVL_Hmi.eModeRequest.
    Suspend : Suspend only in Execute, Unsuspend only in Suspended (else refused with the reason).
    Recipes : ApplyRecipe writes GVL_Recipe_Cell.aRecipes[i] to GVL_Params (Stopped or Idle only).
    Bins    : Empty full bins asks the cell (GVL_Hmi.xEmptyFullBins) to empty every bin whose
              full sensor is on; refused when no bin is full.
    Outputs : eRole, sDenied, xMayOperate / xMayMaintain / xMayEngineer (role or higher);
              axJogPlus/axJogMinus for the cell (GVL_Hmi jog from OPC UA OR the panel's jog
              while Maintenance or higher); xShiftReset (one cycle); iActiveRecipe
*)
FUNCTION_BLOCK FB_HmiPanel
VAR_OUTPUT
    eRole : E_UserRole;
    sDenied : STRING(40);
    xMayOperate : BOOL;        // Operator or higher
    xMayMaintain : BOOL;       // Maintenance or higher
    xMayEngineer : BOOL;       // Engineer
    axJogPlus : ARRAY[1..6] OF BOOL;
    axJogMinus : ARRAY[1..6] OF BOOL;
    xShiftReset : BOOL;
    iActiveRecipe : INT;       // 0 Standard, 1 HighSpeed (retained in GVL_Params)
END_VAR
VAR
    fbAccess : FB_HmiAccess;
    rtStart : R_TRIG;
    rtStop : R_TRIG;
    rtReset : R_TRIG;
    rtClear : R_TRIG;
    rtAbort : R_TRIG;
    rtSuspend : R_TRIG;
    rtUnsuspend : R_TRIG;
    rtAck : R_TRIG;
    rtRecipe : R_TRIG;
    rtShift : R_TRIG;
    rtEmptyBins : R_TRIG;
    rtJog : R_TRIG;
    iLastMode : INT := 1;      // the selector value the panel showed last cycle
    rLastOverride : REAL := 1.0;
    xStoppedOrIdle : BOOL;
    xPanelJog : BOOL;
    xJogArmed : BOOL;          // every panel jog button released once since this login
    xAnyBinFull : BOOL;
    eBin : E_Bin;
    i : INT;
END_VAR
VAR CONSTANT
    OVERRIDE_MIN : REAL := 0.1;
    NEED_OPERATOR : STRING(40) := 'Log in to operate the cell';
    NEED_MAINTENANCE : STRING(40) := 'Maintenance login needed';
    NEED_ENGINEER : STRING(40) := 'Engineer login needed';
    NO_BIN_FULL : STRING(40) := 'No bin is full';
    SUSPEND_IN_EXECUTE : STRING(40) := 'Suspend only in Execute';
    NOT_SUSPENDED : STRING(40) := 'The cell is not suspended';
END_VAR

fbAccess();
eRole := fbAccess.eRole;
xMayOperate := eRole <> E_UserRole.None;
xMayMaintain := eRole = E_UserRole.Maintenance OR eRole = E_UserRole.Engineer;
xMayEngineer := eRole = E_UserRole.Engineer;
xStoppedOrIdle := GVL_Bridge.eState = E_PackMLState.Stopped OR GVL_Bridge.eState = E_PackMLState.Idle;

rtStart(CLK := GVL_HmiPanel.xStart);
rtStop(CLK := GVL_HmiPanel.xStop);
rtReset(CLK := GVL_HmiPanel.xReset);
rtClear(CLK := GVL_HmiPanel.xClear);
rtAbort(CLK := GVL_HmiPanel.xAbort);
rtSuspend(CLK := GVL_HmiPanel.xSuspend);
rtUnsuspend(CLK := GVL_HmiPanel.xUnsuspend);
rtAck(CLK := GVL_HmiPanel.xAckAll);
rtRecipe(CLK := GVL_HmiPanel.xRecipeApply);
rtShift(CLK := GVL_HmiPanel.xShiftReset);
rtEmptyBins(CLK := GVL_HmiPanel.xEmptyFullBins);

// Abort and Stop first and for everyone: a safety-relevant command wins over a start.
IF rtAbort.Q THEN
    GVL_Hmi.eCommand := E_PackMLCommand.Abort;
    fbAccess.Touch();
ELSIF rtStop.Q THEN
    GVL_Hmi.eCommand := E_PackMLCommand.Stop;
    fbAccess.Touch();
ELSIF rtClear.Q THEN
    IF xMayMaintain THEN
        GVL_Hmi.eCommand := E_PackMLCommand.Clear;
        fbAccess.Touch();
    ELSE
        fbAccess.Deny(NEED_MAINTENANCE);
    END_IF
ELSIF rtReset.Q OR rtSuspend.Q OR rtUnsuspend.Q OR rtStart.Q THEN
    IF NOT xMayOperate THEN
        fbAccess.Deny(NEED_OPERATOR);
    ELSIF rtReset.Q THEN
        GVL_Hmi.eCommand := E_PackMLCommand.Reset;
    ELSIF rtSuspend.Q THEN
        IF GVL_Bridge.eState = E_PackMLState.Execute THEN
            GVL_Hmi.eCommand := E_PackMLCommand.Suspend;
        ELSE
            fbAccess.Deny(SUSPEND_IN_EXECUTE);
        END_IF
    ELSIF rtUnsuspend.Q THEN
        IF GVL_Bridge.eState = E_PackMLState.Suspended THEN
            GVL_Hmi.eCommand := E_PackMLCommand.Unsuspend;
        ELSE
            fbAccess.Deny(NOT_SUSPENDED);
        END_IF
    ELSE
        GVL_Hmi.eCommand := E_PackMLCommand.Start;
    END_IF
    IF xMayOperate THEN
        fbAccess.Touch();
    END_IF
END_IF
IF rtAck.Q THEN
    IF xMayOperate THEN
        GVL_Hmi.xAlarmAck := TRUE;
        fbAccess.Touch();
    ELSE
        fbAccess.Deny(NEED_OPERATOR);
    END_IF
END_IF

// mode selector: an operator change, only where PackML accepts it
IF GVL_HmiPanel.iModeSelect <> iLastMode THEN
    IF NOT xMayMaintain THEN
        fbAccess.Deny(NEED_MAINTENANCE);
    ELSIF NOT (xStoppedOrIdle OR GVL_Bridge.eState = E_PackMLState.Aborted) THEN
        fbAccess.Deny('Mode change only when stopped');
    ELSE
        CASE GVL_HmiPanel.iModeSelect OF
            1: GVL_Hmi.eModeRequest := E_PackMLMode.Production;
            2: GVL_Hmi.eModeRequest := E_PackMLMode.Maintenance;
            3: GVL_Hmi.eModeRequest := E_PackMLMode.Manual;
        END_CASE   // other values: ignored
        fbAccess.Touch();
    END_IF
END_IF
// the selector shows the request (refused or invalid choices fall back, OPC UA requests show)
CASE GVL_Hmi.eModeRequest OF
    E_PackMLMode.Production: iLastMode := 1;
    E_PackMLMode.Maintenance: iLastMode := 2;
    E_PackMLMode.Manual: iLastMode := 3;
END_CASE
GVL_HmiPanel.iModeSelect := iLastMode;

// speed override set-point, same pattern
IF GVL_HmiPanel.rOverride <> rLastOverride THEN
    IF xMayMaintain THEN
        GVL_Hmi.rOverride := LIMIT(OVERRIDE_MIN, GVL_HmiPanel.rOverride, 1.0);
        fbAccess.Touch();
    ELSE
        fbAccess.Deny(NEED_MAINTENANCE);
    END_IF
END_IF
GVL_HmiPanel.rOverride := GVL_Hmi.rOverride;
rLastOverride := GVL_Hmi.rOverride;

// jog: the panel's buttons act only for Maintenance or higher and only once armed (see the
// header); OPC UA jog (GVL_Hmi) passes through
xPanelJog := FALSE;
FOR i := 1 TO 6 DO
    xPanelJog := xPanelJog OR GVL_HmiPanel.axJogPlus[i] OR GVL_HmiPanel.axJogMinus[i];
END_FOR
IF NOT xMayMaintain THEN
    xJogArmed := FALSE;
ELSIF NOT xPanelJog THEN
    xJogArmed := TRUE;
END_IF
FOR i := 1 TO 6 DO
    axJogPlus[i] := GVL_Hmi.axJogPlus[i] OR (GVL_HmiPanel.axJogPlus[i] AND xJogArmed);
    axJogMinus[i] := GVL_Hmi.axJogMinus[i] OR (GVL_HmiPanel.axJogMinus[i] AND xJogArmed);
END_FOR
rtJog(CLK := xPanelJog);
IF rtJog.Q THEN
    IF xJogArmed THEN
        fbAccess.Touch();
    ELSIF NOT xMayMaintain THEN
        fbAccess.Deny(NEED_MAINTENANCE);
    END_IF
END_IF

// recipes (process parameters): Engineer, only while the cell is stopped or idle
IF rtRecipe.Q THEN
    IF NOT xMayEngineer THEN
        fbAccess.Deny(NEED_ENGINEER);
    ELSIF NOT xStoppedOrIdle THEN
        fbAccess.Deny('Recipes only when stopped or idle');
    ELSIF GVL_HmiPanel.iRecipeSelect >= 0 AND GVL_HmiPanel.iRecipeSelect <= 1 THEN
        ApplyRecipe(GVL_HmiPanel.iRecipeSelect);
        fbAccess.Touch();
    END_IF
END_IF

// shift reset of the production statistics: Engineer
xShiftReset := FALSE;
IF rtShift.Q THEN
    IF xMayEngineer THEN
        xShiftReset := TRUE;
        fbAccess.Touch();
    ELSE
        fbAccess.Deny(NEED_ENGINEER);
    END_IF
END_IF

// emptying the full bins: Maintenance or higher; the cell empties every bin that reports full
IF rtEmptyBins.Q THEN
    xAnyBinFull := FALSE;
    FOR eBin := E_Bin.TypeA TO E_Bin.Quarantine DO
        xAnyBinFull := xAnyBinFull OR GVL_Bridge.axBinFull[eBin];
    END_FOR
    IF NOT xMayMaintain THEN
        fbAccess.Deny(NEED_MAINTENANCE);
    ELSIF NOT xAnyBinFull THEN
        fbAccess.Deny(NO_BIN_FULL);
    ELSE
        GVL_Hmi.xEmptyFullBins := TRUE;
        fbAccess.Touch();
    END_IF
END_IF

iActiveRecipe := GVL_Params.iActiveRecipe;
sDenied := fbAccess.sDenied;
GVL_HmiPanel.xStart := FALSE;
GVL_HmiPanel.xStop := FALSE;
GVL_HmiPanel.xReset := FALSE;
GVL_HmiPanel.xClear := FALSE;
GVL_HmiPanel.xAbort := FALSE;
GVL_HmiPanel.xSuspend := FALSE;
GVL_HmiPanel.xUnsuspend := FALSE;
GVL_HmiPanel.xAckAll := FALSE;
GVL_HmiPanel.xRecipeApply := FALSE;
GVL_HmiPanel.xShiftReset := FALSE;
GVL_HmiPanel.xEmptyFullBins := FALSE;
