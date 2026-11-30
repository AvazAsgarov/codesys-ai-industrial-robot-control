// Operator panel of the CODESYS Visualization: buttons and selectors write here; FB_HmiPanel
// turns them into the cell's commands (GVL_Hmi) when the logged-in role allows it. Buttons are
// one-shot: cleared after use. Jog buttons are held while pressed.
{attribute 'qualified_only'}
VAR_GLOBAL
    xStart : BOOL;
    xStop : BOOL;
    xReset : BOOL;
    xClear : BOOL;
    xAbort : BOOL;
    xSuspend : BOOL;
    xUnsuspend : BOOL;
    xAckAll : BOOL;                                        // acknowledge all alarms
    iModeSelect : INT := 1;                                // 1 Production, 2 Maintenance, 3 Manual
    // login (FB_HmiAccess)
    iLoginRole : INT := 1;                                 // 1 Operator, 2 Maintenance, 3 Engineer
    axPinKey : ARRAY[0..9] OF BOOL;                        // keypad digits
    xPinClear : BOOL;                                      // keypad C: start the PIN again
    diPin : DINT;                                          // typed PIN, cleared after every login attempt
    iPinDigits : INT;                                      // digits typed so far (the screen shows only this)
    xLogin : BOOL;
    xLogout : BOOL;
    // maintenance
    axJogPlus : ARRAY[1..6] OF BOOL;                       // held while pressed
    axJogMinus : ARRAY[1..6] OF BOOL;
    rOverride : REAL := 1.0;                               // speed override set-point ]0, 1]
    xEmptyFullBins : BOOL;                                 // empty every bin that reports full
    iRecipeSelect : INT;                                   // 0 Standard, 1 HighSpeed
    xRecipeApply : BOOL;
    xShiftReset : BOOL;                                    // restart the production statistics
END_VAR
