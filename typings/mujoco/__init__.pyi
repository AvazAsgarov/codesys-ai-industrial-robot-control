"""Minimal type stubs for the parts of the MuJoCo Python bindings this project uses.

MuJoCo ships without stubs; pyright runs in strict mode on ``src/airc``. Extend as needed.
"""

import numpy as np
from numpy.typing import NDArray

_F64 = NDArray[np.float64]
_I32 = NDArray[np.int32]

class _Named:
    id: int
    name: str

class _Contacts:
    geom1: _I32
    geom2: _I32

class _Statistic:
    extent: float
    center: _F64

class mjtGeom:  # noqa: N801 - MuJoCo's name
    mjGEOM_CYLINDER: int  # noqa: N815 - MuJoCo's name

class MjModel:
    stat: _Statistic
    nq: int
    ngeom: int
    geom_bodyid: _I32
    geom_group: _I32
    geom_type: _I32
    geom_contype: _I32
    geom_conaffinity: _I32
    geom_pos: _F64
    geom_size: _F64
    body_mass: _F64
    body_ipos: _F64
    body_iquat: _F64
    body_inertia: _F64
    site_bodyid: _I32
    site_pos: _F64
    site_quat: _F64
    geom_rgba: NDArray[np.float32]
    body_mocapid: _I32
    nlight: int
    light_dir: _F64
    light_diffuse: _F64
    cam_fovy: _F64
    njnt: int
    nu: int
    nbody: int
    neq: int
    jnt_qposadr: _I32
    jnt_dofadr: _I32
    body_jntadr: _I32
    eq_data: _F64
    dof_damping: _F64
    @staticmethod
    def from_xml_string(xml: str) -> MjModel: ...
    def joint(self, key: int | str) -> _Named: ...
    def body(self, key: int | str) -> _Named: ...
    def geom(self, key: int | str) -> _Named: ...
    def site(self, key: int | str) -> _Named: ...
    def equality(self, key: int | str) -> _Named: ...
    def camera(self, key: int | str) -> _Named: ...

class MjData:
    time: float
    ncon: int
    contact: _Contacts
    cam_xpos: _F64
    mocap_pos: _F64
    mocap_quat: _F64
    cam_xmat: _F64
    qpos: _F64
    qvel: _F64
    ctrl: _F64
    xpos: _F64
    xquat: _F64
    xmat: _F64
    site_xpos: _F64
    site_xmat: _F64
    actuator_force: _F64
    qfrc_actuator: _F64
    eq_active: NDArray[np.uint8]
    def __init__(self, model: MjModel) -> None: ...

class MjvOption:
    geomgroup: NDArray[np.uint8]
    def __init__(self) -> None: ...

class MjvCamera:
    azimuth: float
    elevation: float
    distance: float
    lookat: _F64
    def __init__(self) -> None: ...

class Renderer:
    def __init__(self, model: MjModel, height: int = 240, width: int = 320) -> None: ...
    def update_scene(
        self,
        data: MjData,
        camera: int | str | MjvCamera = -1,
        scene_option: MjvOption | None = None,
    ) -> None: ...
    def render(self) -> NDArray[np.uint8]: ...
    def enable_segmentation_rendering(self) -> None: ...
    def close(self) -> None: ...

def mj_step(m: MjModel, d: MjData, nstep: int = 1) -> None: ...
def mj_forward(m: MjModel, d: MjData) -> None: ...
def mj_ray(
    m: MjModel,
    d: MjData,
    pnt: _F64,
    vec: _F64,
    geomgroup: NDArray[np.uint8] | None,
    flg_static: int,
    bodyexclude: int,
    geomid: _I32,
) -> float: ...
def mju_mat2Quat(quat: _F64, mat: _F64) -> None: ...  # noqa: N802 - MuJoCo's name
def mju_quat2Mat(res: _F64, quat: _F64) -> None: ...  # noqa: N802 - MuJoCo's name
def mju_negQuat(res: _F64, quat: _F64) -> None: ...  # noqa: N802 - MuJoCo's name
def mju_mulQuat(res: _F64, quat1: _F64, quat2: _F64) -> None: ...  # noqa: N802 - MuJoCo's name
