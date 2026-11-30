// Operator roles of the HMI login (FB_HmiAccess). Each role includes the rights of the ones before it.
{attribute 'qualified_only'}
{attribute 'strict'}
TYPE E_UserRole :
(
    None := 0,          // not logged in: Stop and Abort only
    Operator := 1,      // + Reset, Start, Suspend, Unsuspend, Acknowledge
    Maintenance := 2,   // + Clear, mode change, jog, speed override, empty full bins
    Engineer := 3       // + recipe apply (process parameters), shift reset
);
END_TYPE
