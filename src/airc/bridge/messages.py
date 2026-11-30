"""Values exchanged with the PLC each bridge cycle (units as in the PLC: mm, degrees)."""

from dataclasses import dataclass, field
from enum import IntEnum

Six = tuple[float, float, float, float, float, float]


class PackMLCommand(IntEnum):
    """``E_PackMLCommand`` of the PLC."""

    NONE = 0
    RESET = 1
    START = 2
    STOP = 3
    HOLD = 4
    UNHOLD = 5
    SUSPEND = 6
    UNSUSPEND = 7
    ABORT = 8
    CLEAR = 9
    COMPLETE = 10


class PackMLState(IntEnum):
    """``E_PackMLState`` of the PLC (ISA-TR88 numbering)."""

    UNDEFINED = 0
    CLEARING = 1
    STOPPED = 2
    STARTING = 3
    IDLE = 4
    SUSPENDED = 5
    EXECUTE = 6
    STOPPING = 7
    ABORTING = 8
    ABORTED = 9
    HOLDING = 10
    HELD = 11
    UNHOLDING = 12
    SUSPENDING = 13
    UNSUSPENDING = 14
    RESETTING = 15
    COMPLETING = 16
    COMPLETE = 17


class Quality(IntEnum):
    """``E_Quality`` of the PLC (spec section 6.3)."""

    UNKNOWN = 0
    OK = 1
    REWORK = 2
    SCRAP = 3


class Bin(IntEnum):
    """``E_Bin`` of the PLC: one bin per good part type, then the quality bins."""

    TYPE_A = 0
    TYPE_B = 1
    TYPE_C = 2
    REWORK = 3
    SCRAP = 4
    QUARANTINE = 5


class DecisionSource(IntEnum):
    """``E_DecisionSource`` of the PLC: where a part's quality decision came from."""

    NONE = 0
    AI = 1
    FALLBACK = 2


def _plc_name(name: str) -> str:
    """``RELEASE_ESTOP`` -> ``ReleaseEStop``: the member name as written in the PLC enum."""
    return "".join("EStop" if w == "ESTOP" else w.title() for w in name.split("_"))


class PackMLMode(IntEnum):
    """``E_PackMLMode`` of the PLC."""

    PRODUCTION = 1
    MAINTENANCE = 2
    MANUAL = 3


class PickStep(IntEnum):
    """``E_PickStep`` of the PLC (steps of ``FB_PickSequence``)."""

    IDLE = 0
    MOVE_HOME = 1
    MOVE_READY = 2
    WAIT_PART = 3
    START_TRACKING = 4
    APPROACH = 5
    DESCEND = 6
    GRIP = 7
    LIFT = 8
    MOVE_TO_BIN = 9
    RELEASE = 10
    RETRACT = 11
    ABORTING = 12
    ABORTED = 13
    ERROR = 14
    RECOVER_LIFT = 15

    @property
    def plc_name(self) -> str:
        """The member name as written in the PLC enum."""
        return _plc_name(self.name)


class AlarmClass(IntEnum):
    """``E_AlarmClass`` of the PLC: Critical -> Abort, Error -> Stop."""

    INFO = 0
    WARNING = 1
    ERROR = 2
    CRITICAL = 3


class AlarmId(IntEnum):
    """``E_AlarmId`` of the PLC (``plc/src/Types/E_AlarmId.st``)."""

    NONE = 0
    ESTOP = 1
    DOOR_OPEN = 2
    BRIDGE_LOST = 3
    AXIS_GROUP_ERROR = 4
    CONVEYOR_ERROR = 5
    FOLLOWING_ERROR_WARN = 6
    FOLLOWING_ERROR_FAULT = 7
    FEEDBACK_STALE = 8
    VACUUM_NO_GRIP = 9
    VACUUM_LOST = 10
    PART_MISSED = 11
    BIN_FULL = 12
    VISION_MISSING = 13
    DECISION_FALLBACK = 14
    LOW_CONFIDENCE = 15
    QUEUE_OVERFLOW = 16

    @property
    def plc_name(self) -> str:
        """The member name as written in the PLC enum (``EStop``, ``DoorOpen``, ...)."""
        return _plc_name(self.name)


# Class and operator text of every alarm, as in GVL_AlarmDefs.aDefs.
ALARM_DEFS: dict[AlarmId, tuple[AlarmClass, str]] = {
    AlarmId.NONE: (AlarmClass.INFO, "No alarm"),
    AlarmId.ESTOP: (AlarmClass.CRITICAL, "Emergency stop pressed"),
    AlarmId.DOOR_OPEN: (AlarmClass.CRITICAL, "Safety door opened in automatic mode"),
    AlarmId.BRIDGE_LOST: (AlarmClass.CRITICAL, "Connection to the digital twin bridge lost"),
    AlarmId.AXIS_GROUP_ERROR: (AlarmClass.CRITICAL, "Robot axis group error"),
    AlarmId.CONVEYOR_ERROR: (AlarmClass.ERROR, "Conveyor axis error"),
    AlarmId.FOLLOWING_ERROR_WARN: (
        AlarmClass.WARNING,
        "Joint following error above warning limit",
    ),
    AlarmId.FOLLOWING_ERROR_FAULT: (
        AlarmClass.CRITICAL,
        "Joint following error above fault limit",
    ),
    AlarmId.FEEDBACK_STALE: (AlarmClass.CRITICAL, "Joint feedback not updated"),
    AlarmId.VACUUM_NO_GRIP: (AlarmClass.ERROR, "Vacuum not reached - part not gripped"),
    AlarmId.VACUUM_LOST: (AlarmClass.ERROR, "Vacuum lost while carrying a part"),
    AlarmId.PART_MISSED: (AlarmClass.WARNING, "Part left the pick window unpicked"),
    AlarmId.BIN_FULL: (
        AlarmClass.WARNING,
        "A bin is full - cell suspended until it is emptied",
    ),
    AlarmId.VISION_MISSING: (AlarmClass.WARNING, "No vision result for a captured part"),
    AlarmId.DECISION_FALLBACK: (AlarmClass.WARNING, "AI decision late - fallback rule used"),
    AlarmId.LOW_CONFIDENCE: (
        AlarmClass.WARNING,
        "Low detection confidence - part quarantined",
    ),
    AlarmId.QUEUE_OVERFLOW: (AlarmClass.ERROR, "Part queue full"),
}


class TriageAdvice(IntEnum):
    """``E_TriageAdvice`` of the PLC: the corrective action suggested for an alarm."""

    NONE = 0
    RELEASE_ESTOP = 1
    CLOSE_DOOR = 2
    CHECK_BRIDGE = 3
    EMPTY_BIN = 4
    CHECK_GRIPPER = 5
    CHECK_VISION = 6
    CHECK_ROBOT = 7
    CALL_MAINTENANCE = 8

    @property
    def plc_name(self) -> str:
        """The member name as written in the PLC enum (``ReleaseEStop``, ...)."""
        return _plc_name(self.name)


ZERO6: Six = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class CaptureMsg:
    """Capture request (``GVL_Bridge.stCapture``): a new request has a new ``seq``."""

    seq: int = 0
    part_id: int = 0
    belt_pos_mm: float = 0.0


@dataclass(frozen=True)
class VisionMsg:
    """Vision result (``GVL_Bridge.stVision``); class index as in ``GVL_Params.aClassToBin``."""

    seq: int
    part_id: int
    valid: bool
    cls: int
    confidence: float
    x_mm: float
    y_mm: float
    theta_deg: float


@dataclass(frozen=True)
class DecisionMsg:
    """Quality decision (``GVL_Bridge.stDecision``, ``ST_DecisionMsg``): a new one has a new seq.

    The PLC marks every decision message it accepts as ``E_DecisionSource.Ai``; its own
    deadline produces the fallback.
    """

    seq: int
    part_id: int
    quality: Quality
    quality_prob: float
    ident_reliable: bool


@dataclass(frozen=True)
class TriageMsg:
    """Alarm triage advice (``GVL_Bridge.stTriage``, ``ST_TriageMsg``): a new one has a new seq.

    Advisory only: the PLC shows it on the HMI and never acts on it. ``ai`` is TRUE when
    THX-02 answered, FALSE for the bridge's rule fallback (then ``confidence`` is 1.0).
    """

    seq: int
    alarm: int  # E_AlarmId the advice answers
    advice: TriageAdvice
    confidence: float  # 0..1
    ai: bool


@dataclass(frozen=True)
class PlcDiagnostics:
    """Alarm and sequence state of the cell (``PRG_Main.fbCell``), read with every cycle."""

    newest_alarm: int = 0  # E_AlarmId of the last alarm raised (it stays after a reset)
    error_active: bool = False  # an Error-class alarm is active or unacknowledged
    critical_active: bool = False  # a Critical-class alarm is active or unacknowledged
    pick_step: int = 0
    worst_joint: int = 0
    following_error_deg: Six = ZERO6


@dataclass(frozen=True)
class PlcOutputs:
    """What the bridge reads from the PLC every cycle."""

    joint_sp_deg: Six = ZERO6
    setpoint_seq: int = 0
    belt_pos_mm: float = 0.0
    belt_vel_mm_s: float = 0.0
    vacuum_on: bool = False
    capture: CaptureMsg = field(default_factory=CaptureMsg)
    state: int = 0
    mode: int = 0
    diag: PlcDiagnostics = field(default_factory=PlcDiagnostics)
    # Per bin (E_Bin order): +1 each time the operator empties it ("Empty full bins" on the HMI).
    # None: the PLC application does not publish it (built before the button).
    bin_empty_seq: tuple[int, ...] | None = None


@dataclass(frozen=True)
class PlcInputs:
    """What the bridge writes to the PLC every cycle (messages are written separately)."""

    heartbeat: bool
    twin_active: bool
    joint_fb_deg: Six
    joint_torque_nm: Six
    feedback_seq: int
    feedback_for_seq: int
    pe1: bool
    pe2: bool
    vacuum_ok: bool
    bin_full: tuple[bool, bool, bool, bool, bool, bool]
    door_closed: bool
    estop_ok: bool
    # A decision service is configured: the PLC waits for ``stDecision`` up to its deadline.
    # FALSE: the PLC decides each part by its rule as soon as vision has identified it.
    decision_active: bool = False
