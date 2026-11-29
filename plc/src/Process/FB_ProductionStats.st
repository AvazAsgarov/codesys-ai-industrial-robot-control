(*
    FB_ProductionStats
    Purpose : Production statistics since the last shift reset: parts per bin group, parts per
              minute in Execute, and OEE = availability x performance x quality.
              Availability = time in Execute / time the cell was started (not Stopped or Idle);
              performance = parts per minute / GVL_Params.rNominalPartsPerMin (max 1);
              quality = good parts (type bins) / all placed parts.
              History: parts placed and the largest following error per bucket (tBucket), last 12.
              Counts grow by the parts placed into each bin; emptying a bin adds nothing and
              keeps the shift's counts.
    Inputs  : eState; cumulative bin counts (good = TypeA..C); lrFollowErr (worst joint) [deg];
              xReset (shift reset, one cycle); tBucket (history bucket, default 1 minute)
    Outputs : counts, rates and history (see VAR_OUTPUT)
*)
FUNCTION_BLOCK FB_ProductionStats
VAR_INPUT
    eState : E_PackMLState;
    uiTypeABin : UINT;
    uiTypeBBin : UINT;
    uiTypeCBin : UINT;
    uiReworkBin : UINT;
    uiScrapBin : UINT;
    uiQuarantineBin : UINT;
    lrFollowErr : LREAL;
    xReset : BOOL;
    tBucket : TIME := T#1M;
END_VAR
VAR_OUTPUT
    uiGood : UINT;
    uiRework : UINT;
    uiScrap : UINT;
    uiQuarantine : UINT;
    uiTotal : UINT;
    rPartsPerMin : REAL;
    rAvailability : REAL;
    rPerformance : REAL;
    rQuality : REAL;
    rOee : REAL;
    rExecuteMin : REAL;
    auiPpmHistory : ARRAY[1..HISTORY] OF UINT;      // 1 = oldest, HISTORY = last bucket
    arFollowErrHistory : ARRAY[1..HISTORY] OF REAL;
END_VAR
VAR
    xInit : BOOL;
    auiLast : ARRAY[1..6] OF UINT;      // bin counts last cycle: TypeA, TypeB, TypeC, Rework, Scrap, Quarantine
    auiNow : ARRAY[1..6] OF UINT;
    auiAdded : ARRAY[1..6] OF UINT;     // parts placed since the last cycle
    tNow : TIME;
    tLast : TIME;
    tDelta : TIME;
    tExecute : TIME;
    tPlanned : TIME;
    tInBucket : TIME;
    uiBucketStartTotal : UINT;
    rBucketMaxErr : REAL;
    i : INT;
END_VAR
VAR CONSTANT
    HISTORY : INT := 12;
    MIN_EXECUTE_MIN : REAL := 0.05;     // no rate before 3 s in Execute
END_VAR

tNow := TIME();
auiNow[1] := uiTypeABin;
auiNow[2] := uiTypeBBin;
auiNow[3] := uiTypeCBin;
auiNow[4] := uiReworkBin;
auiNow[5] := uiScrapBin;
auiNow[6] := uiQuarantineBin;
IF NOT xInit OR xReset THEN
    auiLast := auiNow;
    uiGood := 0;
    uiRework := 0;
    uiScrap := 0;
    uiQuarantine := 0;
    tExecute := T#0S;
    tPlanned := T#0S;
    tInBucket := T#0S;
    uiBucketStartTotal := 0;
    rBucketMaxErr := 0;
    FOR i := 1 TO HISTORY DO
        auiPpmHistory[i] := 0;
        arFollowErrHistory[i] := 0;
    END_FOR
    tLast := tNow;
    xInit := TRUE;
END_IF
// parts placed since the last cycle; a count that went down (bin emptied) adds nothing
FOR i := 1 TO 6 DO
    IF auiNow[i] > auiLast[i] THEN
        auiAdded[i] := auiNow[i] - auiLast[i];
    ELSE
        auiAdded[i] := 0;
    END_IF
END_FOR
auiLast := auiNow;
uiGood := uiGood + auiAdded[1] + auiAdded[2] + auiAdded[3];
uiRework := uiRework + auiAdded[4];
uiScrap := uiScrap + auiAdded[5];
uiQuarantine := uiQuarantine + auiAdded[6];
uiTotal := uiGood + uiRework + uiScrap + uiQuarantine;

tDelta := tNow - tLast;
tLast := tNow;
IF eState = E_PackMLState.Execute THEN
    tExecute := tExecute + tDelta;
END_IF
IF eState <> E_PackMLState.Stopped AND eState <> E_PackMLState.Idle THEN
    tPlanned := tPlanned + tDelta;
END_IF

rExecuteMin := TIME_TO_REAL(tExecute) / 60000.0;
IF rExecuteMin > MIN_EXECUTE_MIN THEN
    rPartsPerMin := UINT_TO_REAL(uiTotal) / rExecuteMin;
ELSE
    rPartsPerMin := 0;
END_IF
IF tPlanned > T#0S THEN
    rAvailability := TIME_TO_REAL(tExecute) / TIME_TO_REAL(tPlanned);
ELSE
    rAvailability := 0;
END_IF
IF GVL_Params.rNominalPartsPerMin > 0 THEN
    rPerformance := MIN(1.0, rPartsPerMin / GVL_Params.rNominalPartsPerMin);
ELSE
    rPerformance := 0;
END_IF
IF uiTotal > 0 THEN
    rQuality := UINT_TO_REAL(uiGood) / UINT_TO_REAL(uiTotal);
ELSE
    rQuality := 0;
END_IF
rOee := rAvailability * rPerformance * rQuality;

// history buckets
rBucketMaxErr := MAX(rBucketMaxErr, LREAL_TO_REAL(ABS(lrFollowErr)));
tInBucket := tInBucket + tDelta;
IF tBucket > T#0S AND tInBucket >= tBucket THEN
    FOR i := 1 TO HISTORY - 1 DO
        auiPpmHistory[i] := auiPpmHistory[i + 1];
        arFollowErrHistory[i] := arFollowErrHistory[i + 1];
    END_FOR
    auiPpmHistory[HISTORY] := uiTotal - uiBucketStartTotal;
    arFollowErrHistory[HISTORY] := rBucketMaxErr;
    uiBucketStartTotal := uiTotal;
    rBucketMaxErr := 0;
    tInBucket := tInBucket - tBucket;
    IF tInBucket >= tBucket THEN   // a long pause or a shorter bucket: start afresh, no catch-up
        tInBucket := T#0S;
    END_IF
END_IF
