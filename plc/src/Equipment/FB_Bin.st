(*
    FB_Bin
    Purpose : Output bin: counts placed parts and reports the full sensor.
    Inputs  : eBin - which bin; xFullSensor; xPlaced - rising edge = one part placed
    Outputs : uiCount - parts in the bin since it was last emptied, xFull, udiEmptied
    Methods : Empty() - the operator empties the bin: the count restarts, udiEmptied counts it
*)
FUNCTION_BLOCK FB_Bin
VAR_INPUT
    eBin : E_Bin;
    xFullSensor : BOOL;
    xPlaced : BOOL;
END_VAR
VAR_OUTPUT
    uiCount : UINT;
    xFull : BOOL;
    udiEmptied : UDINT;        // times the bin was emptied (the bridge empties the twin's bin)
END_VAR
VAR
    rtPlaced : R_TRIG;
END_VAR

rtPlaced(CLK := xPlaced);
IF rtPlaced.Q THEN
    uiCount := uiCount + 1;
END_IF
xFull := xFullSensor;
