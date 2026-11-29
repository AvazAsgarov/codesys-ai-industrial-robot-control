from contextlib import AbstractContextManager

from mujoco import MjData, MjModel, MjvOption

class Handle:
    opt: MjvOption
    def sync(self) -> None: ...
    def close(self) -> None: ...
    def is_running(self) -> bool: ...
    def lock(self) -> AbstractContextManager[None]: ...

def launch_passive(
    model: MjModel,
    data: MjData,
    *,
    show_left_ui: bool = True,
    show_right_ui: bool = True,
) -> Handle: ...
