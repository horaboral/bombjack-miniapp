"""vulture_from_video.py — GAL sprite frames taken DIRECTLY from the existing
moving-neck video (no recompositing): friend_vulture_full.mp4 already contains
the face + moving neck on the vulture body.

Per frame:
  1. white-bg removal: connected white components that touch the border -> alpha 0
     (the white ruff stays: it never touches the border)
  2. keep the largest alpha component (drops the "Made on ..." watermark and specks)
  3. crop to bbox, scale to fill ~97% of a 256x256 canvas, centre it
  4. write assets/final_small/vulture/f_001..f_053.png + verify (incl. neck motion)

Usage:  python tools/vulture_from_video.py
"""
import os
import numpy as np
import cv2
from PIL import Image

WS = r"D:\dsh workspace\dsh test project"
SRC = r"D:\ComfyUI-Container\workspace\output\friend_vulture_full.mp4"
OUT_DIR = os.path.join(WS, "assets", "final_small", "vulture")

CANVAS = 256
N_FRAMES = 53
WHITE_MIN = 232   # min-channel threshold for "background white"


def cutout(rgb):
    """rgb: HxWx3 uint8 -> 256x256x4 uint8 RGBA (bg removed, watermark dropped)."""
    H, W = rgb.shape[:2]
    white = (rgb.min(axis=2) >= WHITE_MIN).astype(np.uint8)
    n, lab = cv2.connectedComponents(white, 8)
    border_labels = set(np.unique(np.concatenate([lab[0, :], lab[-1, :], lab[:, 0], lab[:, -1]])))
    border_labels.discard(0)
    bg = np.isin(lab, list(border_labels)) & (lab > 0)
    alpha = np.where(bg, 0, 255).astype(np.uint8)
    # largest component = the monster; everything else (watermark, specks) goes
    n2, lab2, stats, _ = cv2.connectedComponentsWithStats(alpha, 8)
    if n2 > 2:
        biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        alpha = np.where(lab2 == biggest, 255, 0).astype(np.uint8)
    # enclosed background pockets (white triangle between the legs, specks on the
    # branch): near-white components centred in the LOWER half are bg, not ruff
    nw = ((rgb.min(axis=2) >= WHITE_MIN) & (alpha > 0)).astype(np.uint8)
    n3, lab3, st3, cent3 = cv2.connectedComponentsWithStats(nw, 8)
    for ci in range(1, n3):
        if cent3[ci][1] > 0.55 * H:
            alpha[lab3 == ci] = 0
    ys, xs = np.where(alpha > 0)
    if len(ys) == 0:
        return None
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    crop = rgb[y0:y1, x0:x1]
    ca = alpha[y0:y1, x0:x1]
    ch, cw = ca.shape
    s = (CANVAS * 0.97) / max(ch, cw)
    nw, nh = max(1, int(round(cw * s))), max(1, int(round(ch * s)))
    im = Image.fromarray(np.dstack([crop, ca]), "RGBA").resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    canvas.paste(im, ((CANVAS - nw) // 2, (CANVAS - nh) // 2), im)
    return np.array(canvas)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    cap = cv2.VideoCapture(SRC)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    picks = [int(round(i * (total - 1) / (N_FRAMES - 1))) for i in range(N_FRAMES)]
    written = 0
    for i, idx in enumerate(picks):
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            print(f"frame {idx}: READ FAIL")
            continue
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        out = cutout(rgb)
        if out is None:
            print(f"frame {idx}: EMPTY")
            continue
        Image.fromarray(out, "RGBA").save(os.path.join(OUT_DIR, f"f_{i + 1:03d}.png"))
        written += 1
    cap.release()

    # ---- verify ----
    bad = []
    size_sum = 0
    for i in range(1, N_FRAMES + 1):
        p = os.path.join(OUT_DIR, f"f_{i:03d}.png")
        if not os.path.exists(p):
            bad.append((i, "missing")); continue
        im = Image.open(p)
        size_sum += os.path.getsize(p)
        a = np.array(im.convert("RGBA"))
        if im.size != (CANVAS, CANVAS) or im.mode != "RGBA":
            bad.append((i, "size/mode")); continue
        if a[..., 3].sum() == 0:
            bad.append((i, "empty"))
    a1 = np.array(Image.open(os.path.join(OUT_DIR, "f_001.png")).convert("RGBA")).astype(int)
    a27 = np.array(Image.open(os.path.join(OUT_DIR, "f_027.png")).convert("RGBA")).astype(int)
    a53 = np.array(Image.open(os.path.join(OUT_DIR, "f_053.png")).convert("RGBA")).astype(int)
    neck = (slice(95, 150), slice(90, 170))
    d127 = np.abs(a1[neck] - a27[neck]).mean()
    d153 = np.abs(a1[neck] - a53[neck]).mean()
    print(f"written: {written}/{N_FRAMES}; bad={bad}")
    print(f"neck-band motion 1v27={d127:.2f} 1v53={d153:.2f} (0 would mean a frozen neck)")
    print(f"total size: {size_sum / 1024:.0f} KB")
    print("DONE")


if __name__ == "__main__":
    main()