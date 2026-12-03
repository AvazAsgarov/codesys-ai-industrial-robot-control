"""Contact sheet and index of the deck renders: renders/_contact_sheet.jpg and renders/_index.json.

Covers presentation/assets/renders/ except recon/ (the earlier exploration) and clips/.
Usage: ``python tools/uv_run.py python contact_sheet.py``
"""

import json
from pathlib import Path

import cv2
import numpy as np

RENDERS = Path(__file__).resolve().parents[2] / "assets" / "renders"
files = sorted(
    p for p in RENDERS.rglob("*.png") if p.parts[len(RENDERS.parts)] not in ("recon", "clips")
)
tw, th, cols = 320, 200, 6
rows = (len(files) + cols - 1) // cols
sheet = np.full((rows * (th + 26), cols * tw, 3), 255, np.uint8)
index = []
for i, f in enumerate(files):
    im = cv2.imread(str(f), cv2.IMREAD_UNCHANGED)
    h, w = im.shape[:2]
    index.append({"file": f.relative_to(RENDERS).as_posix(), "width": w, "height": h})
    if im.ndim == 3 and im.shape[2] == 4:  # cut-outs on a checker
        a = im[:, :, 3:4].astype(np.float32) / 255
        yy, xx = np.indices((h, w))
        bg = np.where(((yy // 16 + xx // 16) % 2)[:, :, None] == 0, 235, 200).astype(np.float32)
        im = (im[:, :, :3] * a + bg * (1 - a)).astype(np.uint8)
    k = min((tw - 8) / w, th / h)
    im = cv2.resize(im, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_AREA)
    r, c = divmod(i, cols)
    y, x = r * (th + 26), c * tw + 4
    sheet[y : y + im.shape[0], x : x + im.shape[1]] = im
    label = f.relative_to(RENDERS).as_posix()[:46]
    cv2.putText(sheet, label, (x, y + th + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (0, 0, 0), 1, cv2.LINE_AA)
cv2.imwrite(str(RENDERS / "_contact_sheet.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
(RENDERS / "_index.json").write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
print(len(files), "images ->", RENDERS / "_contact_sheet.jpg")
