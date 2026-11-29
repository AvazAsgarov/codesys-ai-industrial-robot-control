(*
    FB_HmiAccess
    Purpose : HMI login. The operator picks a role (GVL_HmiPanel.iLoginRole), types its PIN on the
              keypad (axPinKey 0..9, xPinClear; at most PIN_DIGITS digits, the screen shows only
              how many were typed) and presses Login; a matching PIN sets eRole, a wrong one logs
              out. The PIN is cleared after every attempt. A user without any command for
              GVL_Config.tAutoLogout is logged out. Touch() marks activity; Deny() shows why a
              command was refused (sDenied, for DENIED_SHOW).
    Inputs  : GVL_HmiPanel.iLoginRole, axPinKey, xPinClear, diPin, xLogin, xLogout; GVL_Config
              PINs and tAutoLogout
    Outputs : eRole, sDenied; GVL_HmiPanel.diPin and iPinDigits (the keypad's entry)
*)
FUNCTION_BLOCK FB_HmiAccess
VAR_OUTPUT
    eRole : E_UserRole;
    sDenied : STRING(40);
END_VAR
VAR
    rtLogin : R_TRIG;
    rtLogout : R_TRIG;
    artKey : ARRAY[0..9] OF R_TRIG;
    rtPinClear : R_TRIG;
    tonDenied : TON;
    tLastActivity : TIME;
    eRequested : E_UserRole;
    xPinOk : BOOL;
    i : INT;
END_VAR
VAR CONSTANT
    DENIED_SHOW : TIME := T#5S;
    PIN_DIGITS : INT := 4;
END_VAR

// keypad: each digit key appends one digit (rising edge), C starts again
FOR i := 0 TO 9 DO
    artKey[i](CLK := GVL_HmiPanel.axPinKey[i]);
    IF artKey[i].Q AND GVL_HmiPanel.iPinDigits < PIN_DIGITS THEN
        GVL_HmiPanel.diPin := GVL_HmiPanel.diPin * 10 + INT_TO_DINT(i);
        GVL_HmiPanel.iPinDigits := GVL_HmiPanel.iPinDigits + 1;
    END_IF
    GVL_HmiPanel.axPinKey[i] := FALSE;
END_FOR
rtPinClear(CLK := GVL_HmiPanel.xPinClear);
IF rtPinClear.Q THEN
    GVL_HmiPanel.diPin := 0;
    GVL_HmiPanel.iPinDigits := 0;
END_IF
GVL_HmiPanel.xPinClear := FALSE;

rtLogin(CLK := GVL_HmiPanel.xLogin);
rtLogout(CLK := GVL_HmiPanel.xLogout);

IF rtLogin.Q THEN
    xPinOk := FALSE;
    CASE GVL_HmiPanel.iLoginRole OF
        1: eRequested := E_UserRole.Operator; xPinOk := GVL_HmiPanel.diPin = GVL_Config.OPERATOR_PIN;
        2: eRequested := E_UserRole.Maintenance; xPinOk := GVL_HmiPanel.diPin = GVL_Config.MAINTENANCE_PIN;
        3: eRequested := E_UserRole.Engineer; xPinOk := GVL_HmiPanel.diPin = GVL_Config.ENGINEER_PIN;
    END_CASE
    IF xPinOk THEN
        eRole := eRequested;
        Touch();
        sDenied := '';
    ELSE
        eRole := E_UserRole.None;
        Deny('Wrong PIN or role');
    END_IF
    GVL_HmiPanel.diPin := 0;               // never keep a PIN
    GVL_HmiPanel.iPinDigits := 0;
END_IF
IF rtLogout.Q THEN
    eRole := E_UserRole.None;
END_IF
IF eRole <> E_UserRole.None AND TIME() - tLastActivity >= GVL_Config.tAutoLogout THEN
    eRole := E_UserRole.None;
END_IF

tonDenied(IN := sDenied <> '', PT := DENIED_SHOW);
IF tonDenied.Q THEN
    sDenied := '';
END_IF
GVL_HmiPanel.xLogin := FALSE;
GVL_HmiPanel.xLogout := FALSE;
