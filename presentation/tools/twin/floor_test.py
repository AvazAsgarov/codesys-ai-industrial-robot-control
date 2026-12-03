"""Floor test: the title loop's frame at 3.0 s with each floor variant -> presentation/_preview/.

Usage: ``python tools/uv_run.py --group vision python floor_test.py a b c``
"""

import os
import sys

import cv2
from deckkit import DECK

FRAME = 90  # 3.0 s


def main(variants: list[str]) -> None:
    out = DECK / "_preview"
    out.mkdir(exist_ok=True)
    for v in variants:
        os.environ["DECK_FLOOR"] = v
        import title_loop as tl  # noqa: PLC0415 - reads the floor when it builds the twin

        loop = tl.Loop()
        loop.pose(FRAME)
        s = tl.Shot(loop.twin)
        rgb = s.rgb(tl.camera(FRAME))
        s.close()
        path = out / f"floor_{v}.png"
        cv2.imwrite(str(path), rgb[:, :, ::-1])
        h, w = rgb.shape[:2]
        print("wrote", path, "floor px (mean RGB at the lower left):", rgb[h - 120 : h - 40, 60:300].reshape(-1, 3).mean(0).round())


if __name__ == "__main__":
    main(sys.argv[1:] or ["a", "b", "c"])
