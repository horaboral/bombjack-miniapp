"""vulture_head_zoom.py — regional 1.15x head zoom about the nose anchor.

Operates on the CLEANED assets/final_small/vulture/*.png (256x256 RGBA).
Per frame:
  a. skin mask: (R>90 & R>G & G>=B) OR (HSV H<=25, S 40..170, V>60), alpha>0,
     restricted to the TOP 65% of the alpha bbox (excludes lower neck/body).
     nose anchor = center of skin-mask bbox (approximate, game draws ~56px).
  b. head ellipse: center = skin-mask centroid, radii = bbox half-extents*1.35,
     min radius 30 px.
  c. zoom 1.15x about the nose anchor inside the ellipse: dst p -> src =
     anchor + (p-anchor)/1.15 (cv2.remap bilinear), edge feathered over ~10 px
     (smoothstep blend to the original) so no hard seam; outside unchanged.
  d. if the alpha bbox would exceed the canvas, shrink the WHOLE frame about the
     same anchor by s<1 until it fits with a 2 px margin (anchor stays put).
  e. overwrite in place; final border-ring opaque sum must stay 0 (1px ring
     zeroed as a guard if the zoom ever pushes alpha onto the edge).

Usage:  python vulture_head_zoom.py probe   -> save skin-mask overlays
        python vulture_head_zoom.py run     -> process all 53 frames + montage
"""
import os
import sys
import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.normpath(os.path.join(HERE, "..", "assets"))
VUL = os.path.join(ASSETS, "final_small", "vulture")
BEFORE = os.path.join(ASSETS, "_vulture_before")
FRAMES = [1, 14, 27, 40, 53]
ZOOM = 1.15
FEATHER = 10.0
MARGIN = 2
CANVAS = 256


def read(path):
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if img is None or img.shape[:2] != (CANVAS, CANVAS) or img.shape[2] != 4:
        raise SystemExit(f"bad file {path}")
    return img


def skin_mask(img):
    b, g, r = img[..., 0].astype(int), img[..., 1].astype(int), img[..., 2].astype(int)
    a = img[..., 3]
    hsv = cv2.cvtColor(img[..., :3], cv2.COLOR_BGR2HSV)
    H, S, V = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    rule1 = (r > 90) & (r > g) & (g >= b)
    rule2 = (H <= 25) & (S >= 40) & (S <= 170) & (V > 60)
    m = (rule1 | rule2) & (a > 0)
    ys, xs = np.where(a > 0)
    y1 = ys.max()
    top = ys.min() + int(0.65 * (y1 - ys.min()))
    m[top + 1:, :] = False
    return m, top


def probe():
    for idx in FRAMES:
        img = read(os.path.join(VUL, f"f_{idx:03d}.png"))
        m, top = skin_mask(img)
        n = int(m.sum())
        comp = np.full((CANVAS, CANVAS, 3), 128, np.uint8)
        af = img[..., 3:4].astype(np.float32) / 255.0
        comp[:] = (img[..., :3] * af + 128.0 * (1 - af)).astype(np.uint8)
        comp[m] = (0, 0, 255)
        cv2.imwrite(os.path.join(ASSETS, f"_skin_probe_f{idx:03d}.png"), comp)
        if n:
            ys, xs = np.where(m)
            print(f"f_{idx:03d}: top65_y={top} skin_px={n} bbox x[{xs.min()},{xs.max()}] "
                  f"y[{ys.min()},{ys.max()}] centroid=({xs.mean():.1f},{ys.mean():.1f}) "
                  f"anchor=({(xs.min()+xs.max())/2:.1f},{(ys.min()+ys.max())/2:.1f})")
        else:
            print(f"f_{idx:03d}: top65_y={top} skin_px=0  !! no skin found")


def process(img):
    a = img[..., 3]
    ys, xs = np.where(a > 0)
    if len(ys) == 0:
        return img, None
    m, _ = skin_mask(img)
    info = {"skin_px": int(m.sum())}
    if m.sum() < 20:
        return img, info  # nothing to zoom
    ys2, xs2 = np.where(m)
    ax = (xs2.min() + xs2.max()) / 2.0
    ay = (ys2.min() + ys2.max()) / 2.0
    cx, cy = xs2.mean(), ys2.mean()
    rx = max((xs2.max() - xs2.min()) / 2.0 * 1.35, 30.0)
    ry = max((ys2.max() - ys2.min()) / 2.0 * 1.35, 30.0)
    info.update(anchor=(ax, ay), center=(cx, cy), rx=rx, ry=ry)

    X, Y = np.meshgrid(np.arange(CANVAS, dtype=np.float32),
                       np.arange(CANVAS, dtype=np.float32))
    d = np.sqrt(((X - cx) / rx) ** 2 + ((Y - cy) / ry) ** 2)
    w = np.clip((1.0 - d) * min(rx, ry) / FEATHER, 0.0, 1.0)
    w = w * w * (3 - 2 * w)                      # smoothstep feather
    mx = np.float32(ax + (X - ax) / ZOOM)
    my = np.float32(ay + (Y - ay) / ZOOM)
    zoomed = cv2.remap(img, mx, my, cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    out = (zoomed * w[..., None] + img * (1 - w[..., None]))
    out = out.astype(np.uint8)

    # d. shrink whole frame about the anchor if alpha bbox leaves the 2px margin
    oa = out[..., 3]
    ys3, xs3 = np.where(oa > 0)
    if len(ys3):
        need = (xs3.min() < MARGIN or ys3.min() < MARGIN or
                xs3.max() > CANVAS - 1 - MARGIN or ys3.max() > CANVAS - 1 - MARGIN)
        if need:
            s = min((ax - MARGIN) / max(xs3.min() - ax, 1),
                    (CANVAS - 1 - MARGIN - ax) / max(xs3.max() - ax, 1),
                    (ay - MARGIN) / max(ys3.min() - ay, 1),
                    (CANVAS - 1 - MARGIN - ay) / max(ys3.max() - ay, 1))
            s = min(s, 1.0)
            if s < 1.0:
                sx = np.float32(ax + (X - ax) / s)
                sy = np.float32(ay + (Y - ay) / s)
                out = cv2.remap(out, sx, sy, cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_CONSTANT,
                                borderValue=(0, 0, 0, 0))
                info["shrink_s"] = s

    # e. ring guard: final border ring must stay clean
    ring = np.zeros((CANVAS, CANVAS), bool)
    ring[0, :] = ring[-1, :] = ring[:, 0] = ring[:, -1] = True
    info["ring_before_guard"] = int((ring & (out[..., 3] > 0)).sum())
    out[ring, 3] = 0
    return out, info


def head_size(img, info):
    if not info or "rx" not in info:
        return None
    cx, cy = info["center"]
    rx, ry = info["rx"], info["ry"]
    X, Y = np.meshgrid(np.arange(CANVAS), np.arange(CANVAS))
    d = ((X - cx) / rx) ** 2 + ((Y - cy) / ry) ** 2 <= 1.0
    return int((d & (img[..., 3] > 0)).sum())


def run():
    ratios = []
    shrunk = []
    ring_all = 0
    for idx in range(1, 54):
        p = os.path.join(VUL, f"f_{idx:03d}.png")
        img = read(p)
        before_sz = head_size(img, skin_info(img))
        out, info = process(img)
        after_sz = head_size(out, info)
        if before_sz and after_sz:
            ratios.append(after_sz / before_sz)
        if info and info.get("shrink_s"):
            shrunk.append((idx, round(info["shrink_s"], 3)))
        r = np.zeros((CANVAS, CANVAS), bool)
        r[0, :] = r[-1, :] = r[:, 0] = r[:, -1] = True
        ring_all += int((r & (out[..., 3] > 0)).sum())
        cv2.imwrite(p, out)
    print(f"written 53 frames; border-ring opaque sum (all 53) = {ring_all}")
    print(f"head-region opaque size ratio mean={np.mean(ratios):.3f} "
          f"(min={np.min(ratios):.3f} max={np.max(ratios):.3f})")
    print("shrunk frames:", shrunk if shrunk else "none")

    # ring verification + montage (before on top row, after on bottom row)
    ring_tot = 0
    CELL = 256
    grid = np.zeros((2 * CELL, 5 * CELL, 3), np.uint8)
    for row, src_dir in [(0, BEFORE), (1, VUL)]:
        for col, idx in enumerate(FRAMES):
            img = read(os.path.join(src_dir, f"f_{idx:03d}.png"))
            cell = np.full((CELL, CELL, 3), 128, np.uint8)
            h, w = img.shape[:2]
            ox, oy = (CELL - w) // 2, (CELL - h) // 2
            af = img[..., 3:4].astype(np.float32) / 255.0
            cell[oy:oy + h, ox:ox + w] = (img[..., :3] * af + 128.0 * (1 - af)).astype(np.uint8)
            grid[row * CELL:(row + 1) * CELL, col * CELL:(col + 1) * CELL] = cell
            if row == 1:
                r = np.zeros((CANVAS, CANVAS), bool)
                r[0, :] = r[-1, :] = r[:, 0] = r[:, -1] = True
                ring_tot += int((r & (img[..., 3] > 0)).sum())
    outp = os.path.join(ASSETS, "vulture_headzoom_montage.png")
    cv2.imwrite(outp, grid)
    print("after-state border-ring opaque sum over the 5 montage frames:", ring_tot, "(all-frame check in run loop above)")
    print("montage saved:", outp)


def skin_info(img):
    m, _ = skin_mask(img)
    if m.sum() < 20:
        return None
    ys, xs = np.where(m)
    return {"center": (xs.mean(), ys.mean()),
            "rx": max((xs.max() - xs.min()) / 2 * 1.35, 30.0),
            "ry": max((ys.max() - ys.min()) / 2 * 1.35, 30.0)}


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "probe"
    probe() if mode == "probe" else run()