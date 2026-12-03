"""record_trajectory.py with a clock handshake for the live HMI capture.

Runs ``record_trajectory.main()`` unchanged and, at the recording's first bridge cycle (its time
zero), writes ``{"t0_perf": ..., "t0_wall": ...}`` to the sync file: ``time.perf_counter()`` is one
clock for every process on Windows, so the capture driver can stamp its clicks and screenshots in
seconds of the recording.

Usage (from the repository, the soft-PLC running):
    python tools/uv_run.py --group vision python <this>/livecap_rec.py <sync.json> --out <dir/name> \
        --operate ... -- <airc run arguments>
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import record_trajectory as rt  # noqa: E402

SYNC = Path(sys.argv[1]).resolve()
sys.argv = [sys.argv[0], *sys.argv[2:]]
_orig = rt.Recorder.on_cycle


def on_cycle(self: rt.Recorder, runner: object, out: object, state: object) -> None:
    first = self.t0 is None
    _orig(self, runner, out, state)  # type: ignore[arg-type]
    if first and self.t0 is not None:
        SYNC.write_text(
            json.dumps({"t0_perf": self.t0, "t0_wall": time.time() - (time.perf_counter() - self.t0)}),
            encoding="utf-8",
        )


rt.Recorder.on_cycle = on_cycle  # type: ignore[method-assign]

# record_trajectory's _plain() does not know pydantic models: a scenario fault event (airc Fault)
# would make the meta .json fail to save. Recursion goes through the module global, so this covers
# nested values too.
_plain0 = rt._plain  # noqa: SLF001


def _plain(x: object) -> object:
    if hasattr(x, "model_dump") and not isinstance(x, type):
        return _plain0(x.model_dump())  # type: ignore[union-attr]
    return _plain0(x)


rt._plain = _plain  # noqa: SLF001

if __name__ == "__main__":
    sys.exit(rt.main())
