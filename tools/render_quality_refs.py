"""Render the reference images of good parts that go to THX-02 with every crop.

Writes ``<class name>.png`` for every catalogue class into the configured
``decision.reference_dir`` (``config/cell.yaml``). Needs OpenGL (MuJoCo rendering).

Usage: ``python tools/uv_run.py --group vision python tools/render_quality_refs.py``
"""

import sys

import cv2

from airc.common.config import load_config
from airc.evaluation.quality_eval import render_reference_crops
from airc.twin.config import TwinConfig


def main() -> int:
    """Render and save the references; return the exit code."""
    ref_dir = load_config().decision.reference_dir
    if ref_dir is None:
        print("decision.reference_dir is not set in the cell configuration", file=sys.stderr)
        return 1
    ref_dir.mkdir(parents=True, exist_ok=True)
    for name, crop in render_reference_crops(TwinConfig.load(parts="catalogue")).items():
        path = ref_dir / f"{name}.png"
        if not cv2.imwrite(str(path), cv2.cvtColor(crop, cv2.COLOR_RGB2BGR)):
            print(f"could not write {path}", file=sys.stderr)
            return 1
        print(f"{path} {crop.shape[1]}x{crop.shape[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
