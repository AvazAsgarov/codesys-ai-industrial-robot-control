(*
    PRG_Tests
    Purpose : Calls every simulation test harness (TEST programs in this folder).
    Task    : MainTask, cyclic 4 ms, after PRG_Main
*)
PROGRAM PRG_Tests
VAR
END_VAR

PRG_TestMotionSmoke();
PRG_TestTypes();
PRG_TestPackML();
PRG_TestAlarms();
PRG_TestEquipment();
PRG_TestMotion();
PRG_TestJointMonitor();
PRG_TestTracking();
PRG_TestPick();
PRG_TestCell();
