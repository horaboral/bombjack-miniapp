"""vulture_frames.py — 53-frame animated sprite set: real head (gal.mp4) on headless vulture body.

Pipeline:
 1. Scan gal.mp4 with mediapipe FaceLandmarker; gate on face size, tilt, crop fit, sharpness.
 2. Pick 53 frames stratified across the timeline (best score per contiguous time bucket);
    if fewer than 53 distinct good frames, fill by duplicating the nearest good frame.
 3. Head cutout = vul1.py head_cutout (crop-first, face+hair ellipse + neck trapezoid, de-tilt).
 4. Body: erase vulture's own head+beak+neck (inpaint), white bg -> alpha (boundary flood fill),
    drop watermark islands, scale body to fill ~97% of a 256x256 canvas, centre it.
 5. Composite head at the neck anchor; head (face+hair ellipse) height = 40% of canvas (102px),
    aspect preserved.
 6. Write assets/final_small/vulture/f_001..f_053.png + assets/vulture/preview53.png montage,
    then verify every frame programmatically and print a report.

Usage:  python tools/vulture_frames.py            full run
        python tools/vulture_frames.py --test     composite one frame -> assets/vulture/test_one.png
"""
import os, sys, math
import numpy as np
import cv2
import mediapipe as mp
from PIL import Image, ImageDraw

WS = r"D:\dsh workspace\dsh test project"
SRC = r"C:\Users\gru\Pictures\loj shavale\gal.mp4"
VUL = r"C:\Users\gru\Pictures\loj shavale\vulture.webp"
MODEL = os.path.join(WS, "tools", "face_landmarker.task")
OUT_DIR = os.path.join(WS, "assets", "final_small", "vulture")
VUL_DIR = os.path.join(WS, "assets", "vulture")
PREVIEW = os.path.join(VUL_DIR, "preview53.png")

CANVAS = 256
N_FRAMES = 53
HEAD_PX = 102                      # head (face+hair ellipse) height on canvas = 40%
TILT_MAX = 25.0
FH_MIN = 120                       # min face height px in the 720x1280 source

# ---- body geometry, 1024x1024 art coords ----
ERASE_ELLIPSES = [                 # cx, cy, rx, ry  — pink skull / beak / neck junction
    (240, 300, 140, 165),
    (160, 420, 80, 115),
    (400, 350, 90, 120),
]
ERASE_DILATE = 11
NECK_ANCHOR_256 = (140, 64)        # human face centre on the 256 canvas (sits on the ruff)

base = mp.tasks.BaseOptions(model_asset_path=MODEL)
det = mp.tasks.vision.FaceLandmarker.create_from_options(
    mp.tasks.vision.FaceLandmarkerOptions(base_options=base, num_faces=1))


def geom(rgb):
    H, W = rgb.shape[:2]
    res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    if not res.face_landmarks:
        return None
    lm = res.face_landmarks[0]
    P = lambda i: (lm[i].x * W, lm[i].y * H)
    e1 = ((lm[33].x * W + lm[133].x * W) / 2, (lm[33].y * H + lm[133].y * H) / 2)
    e2 = ((lm[362].x * W + lm[263].x * W) / 2, (lm[362].y * H + lm[263].y * H) / 2)
    tilt = math.degrees(math.atan2(e2[1] - e1[1], e2[0] - e1[0]))
    L, R, chin, top = P(234), P(454), P(152), P(10)
    fw = math.hypot(L[0] - R[0], L[1] - R[1])
    fh = math.hypot(chin[0] - top[0], chin[1] - top[1])
    return dict(em=(e1[0] + e2[0]) / 2, ey=(e1[1] + e2[1]) / 2, tilt=tilt,
                fw=fw, fh=fh, chin=chin[1], top=top[1])


def head_cutout(rgb, g):
    """Crop the head region FIRST, then mask face+hair ellipse + neck trapezoid (vul1.py),
    plus background-ring cleanup so no video-wall slivers ride along."""
    fw, fh, em, ey = g["fw"], g["fh"], g["em"], g["ey"]
    rx, ry = fw * 0.64, fh * 0.92
    neck_d = fh * 1.05  # longer neck so the skin column stays visible and moves with the head (old composite look)
    cx, cy = em, ey + fh * 0.05
    x0, x1 = int(cx - rx * 1.25), int(cx + rx * 1.25)
    y0, y1 = int(cy - ry * 1.25), int(g["chin"] + neck_d + ry * 0.15)
    H, W = rgb.shape[:2]
    ch, cw = y1 - y0, x1 - x0
    if cw <= 0 or ch <= 0:
        return None
    # pad instead of clip: slight frame overflow never eats hair
    pad = np.zeros((ch, cw, 3), np.uint8)
    sx0, sy0, sx1, sy1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if sx1 > sx0 and sy1 > sy0:
        pad[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = rgb[sy0:sy1, sx0:sx1]
    # the face + hair-ellipse top must sit inside the frame (neck bottom is faded, see below)
    if not (cx - 0.6 * fw >= 0 and cx + 0.6 * fw <= W
            and g["ey"] - 0.95 * fh >= 0 and g["chin"] + 0.3 * fh <= H):
        return None
    m = np.zeros((ch, cw), np.uint8)
    lx, ly = cx - x0, cy - y0
    yy0, xx0 = np.mgrid[0:ch, 0:cw]
    cv2.ellipse(m, (int(lx), int(ly)), (int(rx), int(ry)), 0, 0, 360, 255, -1)
    m[yy0 > int(ly + ry * 0.78)] = 0      # trim ellipse bottom corners: shoulders/shirt, not head
    nt = int(g["chin"] - y0)
    cv2.fillPoly(m, [np.array([[lx - fw * 0.46, nt], [lx + fw * 0.46, nt],
                               [lx + fw * 0.56, nt + neck_d], [lx - fw * 0.56, nt + neck_d]], np.int32)], 255)
    valid = np.zeros((ch, cw), np.uint8)
    valid[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = 1   # never show padded (black) frame edge
    m = cv2.GaussianBlur(m, (0, 0), max(2.0, fw * 0.012)) * valid
    fade = np.ones(ch, np.float32)                 # soft neck fade: no hard cut line on the body
    fr = min(1.0, (min(H, y1) - y0) / ch)          # frame bottom inside crop coords
    end_row = min(int(nt + neck_d), int(fr * ch))  # neck polygon bottom, clipped by frame
    f0 = int(end_row * 0.88)  # keep the neck visible; fade only its last bit
    fade[f0:end_row] = np.linspace(1.0, 0.0, end_row - f0)
    fade[end_row:] = 0.0
    m = (m * fade[:, None]).astype(np.uint8)
    # background-ring cleanup: sample the ring just outside the hair ellipse and drop
    # mask pixels close to that colour (video wall slivers), protecting the face core
    ring_src = np.zeros((ch, cw), np.uint8)
    cv2.ellipse(ring_src, (int(lx), int(ly)), (int(rx) + 12, int(ry) + 12), 0, 0, 360, 255, -1)
    ring = (ring_src == 0) & (valid > 0)
    core = np.zeros((ch, cw), np.uint8)
    cv2.ellipse(core, (int(lx), int(ly)), (int(rx * 0.45), int(ry * 0.50)), 0, 0, 360, 255, -1)
    if ring.sum() > 300:
        yy, xx = np.mgrid[0:ch, 0:cw]
        edge = (m > 0) & (cv2.erode(m, np.ones((25, 25), np.uint8)) == 0)   # outer band only
        for side in (0, 1):                       # left/right rings differ (wall vs window)
            sx = xx < lx if side == 0 else xx > lx
            sel = ring.astype(bool) & sx & (yy > ly - ry) & (yy < ly + ry * 0.5)
            if sel.sum() > 150:
                med = np.median(pad[sel], axis=0)
                if med.max() >= 120:              # only strip light bgs; dark bg ~ dark hair
                    d = np.sqrt(((pad.astype(np.int32) - med) ** 2).sum(axis=2))
                    m[(d < 55) & (core == 0) & sx & edge] = 0
        # targeted color rules: cool pale wall band / warm window light (never on this skin)
        rr = pad[:, :, 0].astype(int)
        cool = (pad[:, :, 2].astype(int) > rr + 8) & (pad.max(axis=2) > 100)
        warm = ((rr > 180) & (pad[:, :, 1] > 120) & (pad[:, :, 2] < 110)
                | ((rr > 140) & (rr - pad[:, :, 2] > 60) & (pad[:, :, 2] < 130)))
        m[(cool | warm) & (core == 0)] = 0
    rgba = cv2.cvtColor(pad, cv2.COLOR_RGB2RGBA)
    rgba[..., 3] = m
    ecx, ecy = float(cx - x0), float(cy - y0)
    if abs(g["tilt"]) > 10:
        M = cv2.getRotationMatrix2D((cw / 2, ch / 2), g["tilt"], 1.0)
        rgba = cv2.warpAffine(rgba, M, (cw, ch))
        p = M @ np.array([ecx, ecy, 1.0])        # ellipse centre after de-tilt rotation
        ecx, ecy = float(p[0]), float(p[1])
    return rgba, (ecx, ecy, ry)


def sharpness(rgb, g):
    H, W = rgb.shape[:2]
    x0, x1 = int(max(0, g["em"] - g["fw"])), int(min(W, g["em"] + g["fw"]))
    y0, y1 = int(max(0, g["top"] - g["fh"] * 0.2)), int(min(H, g["chin"] + g["fh"] * 0.5))
    gray = cv2.cvtColor(rgb[y0:y1, x0:x1], cv2.COLOR_RGB2GRAY)
    return cv2.Laplacian(gray, cv2.CV_64F).var()


def scan():
    cap = cv2.VideoCapture(SRC)
    cands = []
    fi = 0
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        g = geom(rgb)
        if g and g["fh"] >= FH_MIN and abs(g["tilt"]) <= TILT_MAX:
            c = head_cutout(rgb, g)               # also enforces crop-fits-frame
            if c is not None:
                cands.append(dict(fi=fi, g=g, sharp=sharpness(rgb, g)))
        fi += 1
    cap.release()
    return cands


def pick(cands):
    """N_FRAMES slots stratified over the timeline; best score per contiguous bucket."""
    cands.sort(key=lambda c: c["fi"])
    k = len(cands)
    sharp_p = float(np.percentile([c["sharp"] for c in cands], 75)) if cands else 1.0
    for c in cands:
        c["score"] = (min(1.0, c["sharp"] / max(1.0, sharp_p))
                      * min(1.0, (c["g"]["fw"] / c["g"]["fh"]) / 0.8)
                      * (1 - abs(c["g"]["tilt"]) / (TILT_MAX + 5)))
    if k >= N_FRAMES:
        buckets = np.array_split(np.arange(k), N_FRAMES)
        chosen = sorted(cands[b[int(np.argmax([cands[i]["score"] for i in b]))]]["fi"] for b in buckets)
        dup = []
    else:
        slots = [round(i * (k - 1) / (N_FRAMES - 1)) for i in range(N_FRAMES)]
        chosen = [cands[s]["fi"] for s in slots]
        dup = [(i + 1, chosen[i]) for i in range(N_FRAMES) if i > 0 and chosen[i] == chosen[i - 1]]
    return chosen, dup


# ---------------- body ----------------
def build_body():
    rgb = np.array(Image.open(VUL).convert("RGB"))
    # white bg -> alpha: flood-fill near-white from the border; enclosed whites stay opaque
    near_white = (rgb.min(axis=2) >= 235).astype(np.uint8)
    h, w = near_white.shape
    for seed in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (w // 2, h - 1), (0, h // 2), (w - 1, h // 2)]:
        if near_white[seed[1], seed[0]]:
            cv2.floodFill(near_white, np.zeros((h + 2, w + 2), np.uint8), seed, 2)
    alpha = np.where(near_white == 2, 0, 255).astype(np.uint8)

    # make the body headless: erase the pink skull/neck + beak by colour (dark body &
    # white collar untouched) so the composited human head can sit on the ruff
    r, g, b = rgb[:, :, 0].astype(int), rgb[:, :, 1].astype(int), rgb[:, :, 2].astype(int)
    pink = (r - b > 20) & (r - g > 15) & (r > 140)
    pink[600:, :] = False                                  # keep the pink feet/legs
    pink = cv2.dilate(pink.astype(np.uint8) * 255, np.ones((15, 15), np.uint8))
    alpha[pink > 0] = 0
    alpha[420:545, 90:245] = 0                             # dark beak tip block

    # drop watermark / floating specks (incl. hair wisps left by the pink erase)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(alpha, 8)
    keep = np.zeros_like(alpha)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] > 800:
            keep[lab == i] = 255
    alpha = cv2.erode(keep, np.ones((3, 3), np.uint8))     # white-halo cleanup
    alpha = cv2.GaussianBlur(alpha, (0, 0), 1.0)

    rgba = np.dstack([rgb, alpha])
    body = Image.fromarray(rgba, "RGBA")

    ys, xs = np.where(alpha > 0)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    s = (CANVAS * 0.97) / max(bw, bh)
    body = body.resize((max(1, int(round(body.width * s))), max(1, int(round(body.height * s)))), Image.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    # centre the body's content bbox on the canvas (canvas_x = (X-x0)*s + ox maps x0 -> ox)
    ox = int(round((CANVAS - bw * s) / 2))
    oy = int(round((CANVAS - bh * s) / 2))
    # exact placement: overwrite the transparent canvas window (no mask blending)
    ba = np.array(body)
    H2, W2 = ba.shape[:2]
    canvas_a = np.zeros((CANVAS, CANVAS, 4), np.uint8)
    cx0, cx1 = max(0, ox), min(CANVAS, ox + W2)
    cy0, cy1 = max(0, oy), min(CANVAS, oy + H2)
    if cx1 > cx0 and cy1 > cy0:
        canvas_a[cy0:cy1, cx0:cx1] = ba[cy0 - oy:cy1 - oy, cx0 - ox:cx1 - ox]
    canvas = Image.fromarray(canvas_a, "RGBA")
    anchor = (float(NECK_ANCHOR_256[0]), float(NECK_ANCHOR_256[1]))
    print(f"body bbox=({x0},{y0})-({x1},{y1}) s={s:.3f} ox={ox} oy={oy} anchor={anchor[0]:.1f},{anchor[1]:.1f}")
    return canvas, anchor


def composite(body_canvas, frame_rgba, anchor):
    """Place cutout so the face+hair ellipse centre lands on the anchor; head height = HEAD_PX."""
    rgba, (ecx, ecy, ery) = frame_rgba
    scale = HEAD_PX / (2 * ery)
    nw = max(1, int(round(rgba.shape[1] * scale)))
    nh = max(1, int(round(rgba.shape[0] * scale)))
    im = Image.fromarray(rgba, "RGBA").resize((nw, nh), Image.LANCZOS)
    layer = Image.new("RGBA", body_canvas.size, (0, 0, 0, 0))
    layer.paste(im, (int(round(anchor[0] - ecx * scale)), int(round(anchor[1] - ecy * scale))))
    out = body_canvas.copy()
    out.alpha_composite(layer)
    return out


def shrink_rgba(im):
    """Bilateral denoise + 48-colour quantize of RGB (alpha untouched) to hit the ~2MB budget."""
    a = np.array(im)
    rgb = cv2.bilateralFilter(a[:, :, :3], 9, 60, 9)
    q = np.array(Image.fromarray(rgb).quantize(colors=48, method=Image.MEDIANCUT).convert("RGB"))
    return Image.fromarray(np.dstack([q, a[:, :, 3]]))


def checker(w, h, s=12):
    y, x = np.mgrid[0:h, 0:w]
    v = ((x // s + y // s) % 2) * 50 + 150
    return np.dstack([v, v, v, np.full((h, w), 255, np.uint8)]).astype(np.uint8)


def read_frame(idx):
    cap = cv2.VideoCapture(SRC)
    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
    ok, bgr = cap.read()
    cap.release()
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB) if ok else None


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(VUL_DIR, exist_ok=True)
    body_canvas, anchor = build_body()
    print(f"body anchor on 256 canvas: ({anchor[0]:.1f}, {anchor[1]:.1f})")

    if "--test" in sys.argv:
        for fi in (660, 510, 480, 630, 645, 555):
            rgb = read_frame(fi)
            g = geom(rgb)
            if not g:
                print(f"test f{fi}: no face"); continue
            c = head_cutout(rgb, g)
            if not c:
                print(f"test f{fi}: crop outside frame"); continue
            out = composite(body_canvas, c, anchor)
            out.save(os.path.join(VUL_DIR, "test_one.png"))
            print(f"test: wrote test_one.png from frame {fi} (tilt={g['tilt']:+.1f} fh={g['fh']:.0f})")
            return
        print("test: no usable frame")
        return

    cands = scan()
    print(f"good candidate frames: {len(cands)} / 693")
    chosen, dup = pick(cands)
    print(f"chosen: {chosen}")
    if dup:
        print(f"duplicated (output slot -> source frame): {dup}")

    # precompute cutouts; replace any broken one with the nearest usable cutout
    cutouts = []
    for fi in chosen:
        rgb = read_frame(fi)
        g = geom(rgb) if rgb is not None else None
        cutouts.append(head_cutout(rgb, g) if g else None)
    for i, c in enumerate(cutouts):
        if c is None:
            j = min((k for k in range(len(cutouts)) if cutouts[k] is not None),
                    key=lambda k: abs(k - i))
            cutouts[i] = cutouts[j]
            print(f"warning: frame {chosen[i]} cutout broken, replaced with {chosen[j]}")
    for oi, (fi, c) in enumerate(zip(chosen, cutouts)):
        out = shrink_rgba(composite(body_canvas, c, anchor))
        out.save(os.path.join(OUT_DIR, f"f_{oi + 1:03d}.png"), optimize=True, compress_level=9)
    print(f"avg head height: {HEAD_PX:.1f}px (fixed target, consistent across frames)")

    # ---- montage 8x7 of 96px tiles on checkerboard ----
    cols, rows, tile = 8, 7, 96
    sheet = Image.new("RGBA", (cols * tile, rows * tile), (255, 255, 255, 255))
    d = ImageDraw.Draw(sheet)
    for i in range(rows * cols):
        x, y = (i % cols) * tile, (i // cols) * tile
        bg = Image.fromarray(checker(tile, tile))
        if i < N_FRAMES:
            fr = Image.open(os.path.join(OUT_DIR, f"f_{i + 1:03d}.png")).resize((tile, tile), Image.LANCZOS)
            bg.alpha_composite(fr)
        sheet.paste(bg, (x, y))
        d.text((x + 3, y + 2), f"{i + 1:03d}", fill=(0, 0, 0))
    sheet.convert("RGB").save(PREVIEW)
    print(f"wrote {PREVIEW}")

    # ---- verify ----
    total = 0
    bad = []
    for i in range(1, N_FRAMES + 1):
        p = os.path.join(OUT_DIR, f"f_{i:03d}.png")
        im = Image.open(p)
        total += os.path.getsize(p)
        a = np.array(im.convert("RGBA"))
        if im.size != (CANVAS, CANVAS) or im.mode != "RGBA":
            bad.append((i, "size/mode")); continue
        if a[..., 3].sum() == 0:
            bad.append((i, "empty")); continue
        if a[64:192, 64:192, 3].max() == 0:
            bad.append((i, "empty centre")); continue
    files = sorted(f for f in os.listdir(OUT_DIR) if f.endswith(".png"))
    print(f"files in dir: {len(files)} (expected {N_FRAMES})")
    print(f"verification: {N_FRAMES - len(bad)}/{N_FRAMES} OK; bad={bad}")
    print(f"total size: {total / 1024:.0f} KB")
    print("DONE")


if __name__ == "__main__":
    main()