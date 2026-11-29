// Alarm triage written by the bridge (THX-02 or rule fallback). A new message has a new udiSeq.
TYPE ST_TriageMsg :
STRUCT
    udiSeq : UDINT;
    eAlarm : E_AlarmId;                 // the alarm it answers
    eAdvice : E_TriageAdvice;
    rConfidence : REAL;                 // 0..1
    xAi : BOOL;                         // TRUE: THX-02 answered; FALSE: the bridge's rule
END_STRUCT
END_TYPE
