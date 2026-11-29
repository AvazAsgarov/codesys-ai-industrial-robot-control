(*
    FB_HmiAccess
    Purpose : HMI login. The operator picks a role (GVL_HmiPanel.iLoginRole) and types its PIN
              (diPin), then presses Login; a matching PIN sets eRole, a wrong one logs out. The PIN
              field is cleared after every attempt. A user without any command for
              GVL_Config.tAutoLogout is logged out. Touch() marks activity; Deny() shows why a
              command was refused (sDenied, for DENIED_SHOW).
    Inputs  : GVL_HmiPanel.iLoginRole, diPin, xLogin, xLogout; GVL_Config PINs and tAutoLogout
    Outputs : eRole, sDenied
*)
FUNCTION_BLOCK FB_HmiAccess
VAR_OUTPUT
    eRole : E_UserRole;
    sDenied : STRING(40);
END_VAR
VAR
    rtLogin : R_TRIG;
    rtLogout : R_TRIG;
    tonDenied : TON;
    tLastActivity : TIME;
    eRequested : E_UserRole;
    xPinOk : BOOL;
END_VAR
VAR CONSTANT
    DENIED_SHOW : TIME := T#5S;
END_VAR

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
    GVL_HmiPanel.diPin := 0;               // never keep a PIN on the screen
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
