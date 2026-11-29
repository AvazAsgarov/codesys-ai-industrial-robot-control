// A command was refused: show the reason for DENIED_SHOW.
METHOD Deny
VAR_INPUT
    sReason : STRING(40);
END_VAR

sDenied := sReason;
tonDenied(IN := FALSE);                // restart the display time
