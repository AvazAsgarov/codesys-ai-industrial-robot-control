// Display data for the CODESYS Visualization, prepared by FB_HmiView (no logic in screens).
{attribute 'qualified_only'}
VAR_GLOBAL
    sState : STRING(20);                                   // PackML state
    sMode : STRING(20);                                    // PackML mode
    sPickStep : STRING(20);                                // robot sequence step
    sNewestAlarm : STRING(80);                             // text of the newest alarm
    xExecute : BOOL;                                       // state groups for the machine bar
    xStopped : BOOL;
    xIdle : BOOL;
    xAborted : BOOL;                                       // Aborting or Aborted
    xHeld : BOOL;                                          // Held, Suspended or their acting states
    xActing : BOOL;                                        // Resetting, Starting, Stopping, Clearing
    xManual : BOOL;
    xAnyAlarm : BOOL;                                      // an alarm is active or unacknowledged
    axAlarm : ARRAY[1..16] OF BOOL;                        // per E_AlarmId: active or unacknowledged
    axAlarmActive : ARRAY[1..16] OF BOOL;                  // per E_AlarmId: condition present
    uiPlaced : UINT;                                       // parts placed (all bins)
    xBeltRunning : BOOL;                                   // conveyor faster than BELT_RUNNING_MM_S
    xRobotMoving : BOOL;                                   // a robot motion command is active
    xAnyBinFull : BOOL;                                    // at least one bin reports full
    xJogPermitted : BOOL;                                  // Manual mode and Execute: jog buttons act
    // --- user and access ---
    sUser : STRING(20);                                    // logged-in role
    xLoggedOut : BOOL;
    xRoleOperator : BOOL;
    xRoleMaintenance : BOOL;
    xRoleEngineer : BOOL;
    xMayOperate : BOOL;                                    // Operator or higher
    xMayMaintain : BOOL;                                   // Maintenance or higher
    xMayEngineer : BOOL;                                   // Engineer: recipes, shift reset
    sDenied : STRING(40);                                  // why the last command was refused (5 s)
    xDenied : BOOL;
    // --- production (FB_ProductionStats, since the last shift reset) ---
    uiGood : UINT;
    uiRework : UINT;
    uiScrap : UINT;
    uiQuarantine : UINT;
    uiTotal : UINT;
    rPartsPerMin : REAL;
    rAvailabilityPct : REAL;
    rPerformancePct : REAL;
    rQualityPct : REAL;
    rOeePct : REAL;
    rExecuteMin : REAL;                                    // minutes in Execute
    auiPpmHistory : ARRAY[1..12] OF UINT;                  // parts per minute, 12 = last minute
    arFollowErrHistory : ARRAY[1..12] OF REAL;             // max following error per minute [deg]
    // --- recipe ---
    sRecipe : STRING(32);
    axRecipe : ARRAY[0..1] OF BOOL;                        // Standard, HighSpeed active
    rBeltSpeed : REAL;
    rLinVelocity : REAL;
    rConfidenceThresholdPct : REAL;
    rDecisionDeadlineMs : REAL;
    // --- vision and AI ---
    xVisionValid : BOOL;
    axVisionClass : ARRAY[0..2] OF BOOL;                   // last answer: box, jar, can
    rVisionConfPct : REAL;
    rVisionX : REAL;
    rVisionY : REAL;
    rVisionTheta : REAL;
    xDecisionActive : BOOL;                                // an AI decision service answers
    axDecisionQuality : ARRAY[1..3] OF BOOL;               // last decision: ok, rework, scrap
    rDecisionProbPct : REAL;
    udiAiDecisions : UDINT;
    udiFallbacks : UDINT;
    xTriageValid : BOOL;                                   // advice shown while its alarm is pending
    axTriage : ARRAY[1..8] OF BOOL;                        // per E_TriageAdvice 1..8
    rTriageConfPct : REAL;                                 // THX-02's confidence in the advice shown, else 0
    xTriageAi : BOOL;                                      // the advice shown comes from THX-02
    xTriageRule : BOOL;                                    // the advice shown is the bridge's rule (fallback)
    sTriageAlarm : STRING(80);
END_VAR
