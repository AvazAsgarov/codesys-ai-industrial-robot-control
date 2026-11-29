// Corrective action suggested for an alarm (THX-02 alarm triage or the bridge's rule). Advisory only.
{attribute 'qualified_only'}
{attribute 'strict'}
TYPE E_TriageAdvice :
(
    None := 0,
    ReleaseEStop := 1,
    CloseDoor := 2,
    CheckBridge := 3,
    EmptyBin := 4,
    CheckGripper := 5,
    CheckVision := 6,
    CheckRobot := 7,
    CallMaintenance := 8
);
END_TYPE
