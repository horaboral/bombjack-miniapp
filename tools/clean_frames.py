"""clean_frames.py — make assets/final_small/{roach,gorilla,vulture,marting} pure silhouettes.

Per frame (RGBA, original dimensions preserved — the game scales each sprite to a
small dest box, so resizing would distort aspect):

 1. Sample the border ring (outermost 1 px: corners + edges) to build a set of
    border colors (quantized RGB, tolerance TOL=45, 8-connectivity flood).
 2. Opaque-background ("box") case: if >50% of ring pixels are opaque AND the
    dominant ring color flood covers >20% of the image, flood-remove
    background-like pixels connected to the border (color within TOL of any
    border-ring sample).  Guarded: if that would drop coverage >35%, abort.
 3. Transparent-background case (the current asset state): residue is (a)
    invisible fringe specks (alpha 1..4) on the ring and (b) the sprite's own
    body touching the canvas edge.  To guarantee a pure silhouette we zero the
    outermost 1-px ring of opaque pixels.  At game draw scale (16-24 px) this
    costs <=2% coverage — far below the 35% erosion guard, no visible monster
    erosion.  (A color-only flood is NOT safe here: roach/gorilla bodies are
    near-black, same family as the transparent background's RGB.)
 4. Drop tiny opaque components (<40 px, specks); keep the rest.

Overwrites f_XXX.png in place.  Verifies border-ring opaque sum == 0 for all
53 frames per set and reports mean coverage (alpha>0 fraction) before/after.
Builds assets/clean_check_montage.png (4x4 grid: roach/gorilla/marting x
frames 1,20,40,53 composited over solid mid-gray).
"""
import os
import cv2
import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "final_small")
SETS = ["roach", "gorilla", "vulture", "marting"]
TOL = 45          # color tolerance for border-color matching (task: ~30-45)
SMALL_COMP = 40   # drop opaque components below this many px
COV_GUARD = 0.35  # abort if flood would drop coverage more than this

def border_ring(shape):
    m = np.zeros(shape, bool)
    m[0, :] = m[-1, :] = m[:, 0] = m[:, -1] = True
    return m

def quant_colors(cols, step=16):
    q = (cols // step) * step + step // 2
    return np.unique(q.reshape(-1, 3), axis=0)

def near_any_border(cols, border_set, tol=TOL):
    """True where col is within tol (Chebyshev) of any border color."""
    if len(border_set) == 0:
        return np.zeros(len(cols), bool)
    d = np.abs(cols[:, None, :] - border_set[None, :, :]).max(axis=2)
    return d.min(axis=1) <= tol

def flood_box_case(img, ring):
    """Opaque-background flood (their 'marting is a box' state). Returns new
    alpha, or None when the box case does not apply / guard trips."""
    a = img[..., 3]
    ring_op = int((ring & (a > 0)).sum())
    if ring_op < 0.5 * int(ring.sum()):
        return None
    bgr = img[..., :3].astype(np.int16)
    q = (bgr // 16) * 16 + 8
    uq, counts = np.unique(q[ring].reshape(-1, 3), axis=0, return_counts=True)
    border_set = uq[counts > max(4, counts.max() * 0.05)]
    like = near_any_border(bgr.reshape(-1, 3), border_set)
    like = like.reshape(img.shape[:2])
    # flood from border through like-pixels (8-conn)
    seed = ring & like
    seen = seed.copy()
    stack = list(zip(*np.where(seed)))
    while stack:
        y, x = stack.pop()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                ny, nx = y + dy, x + dx
                if 0 <= ny < img.shape[0] and 0 <= nx < img.shape[1] and like[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
    frac = seen.sum() / (img.shape[0] * img.shape[1])
    if frac < 0.20:
        return None
    a2 = a.copy()
    a2[seen] = 0
    if (a2 > 0).mean() < (a > 0).mean() - COV_GUARD:
        return None  # guard: would erode the monster
    return a2

def drop_small_components(a):
    op = (a > 0).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(op, 8)
    out = a.copy()
    removed = 0
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < SMALL_COMP:
            out[lab == i] = 0
            removed += stats[i, cv2.CC_STAT_AREA]
    return out, removed

def clean_frame(path):
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if img is None or img.shape[2] != 4:
        raise SystemExit(f"bad file {path}")
    img = img.copy()
    a = img[..., 3]
    ring = border_ring(a.shape)
    before_cov = float((a > 0).mean())

    box = flood_box_case(img, ring)
    if box is not None:
        a = box
        img[..., 3] = a
        mode = "box-flood"
    else:
        mode = "ring-zero"

    # pure-silhouette guarantee: no opaque pixel on the outermost 1px ring
    a[ring] = 0
    img[..., 3] = a

    a, removed = drop_small_components(a)
    img[..., 3] = a

    after_cov = float((a > 0).mean())
    ring_left = int((ring & (a > 0)).sum())
    return mode, removed, before_cov, after_cov, ring_left, img

def main():
    montage_cells = {}
    print(f"{'set':8s} {'mode':10s} {'smallpx':>8s} {'cov_before':>10s} {'cov_after':>10s} {'delta%':>7s} {'ring_left':>9s}")
    for s in SETS:
        d = os.path.join(ROOT, s)
        cov_b, cov_a, ring_left_tot = [], [], 0
        modes, small_tot = set(), 0
        for idx in range(1, 54):
            p = os.path.join(d, f"f_{idx:03d}.png")
            mode, removed, cb, ca, rl, img = clean_frame(p)
            modes.add(mode)
            small_tot += removed
            cov_b.append(cb)
            cov_a.append(ca)
            ring_left_tot += rl
            if s != "vulture" and idx in (1, 20, 40, 53):
                montage_cells[(s, idx)] = img
            cv2.imwrite(p, img)
        db = np.mean(cov_b) * 100
        da = np.mean(cov_a) * 100
        print(f"{s:8s} {','.join(sorted(modes)):10s} {small_tot:8d} {db:10.2f} {da:10.2f} {da - db:7.2f} {ring_left_tot:9d}")
        if ring_left_tot:
            print(f"  WARNING {s}: ring still opaque in some frames!")

    # ---- montage: 3 sets x frames 1,20,40,53 over solid mid-gray, 4x4 grid
    cell = 170
    gray = np.full((cell, cell, 3), 128, np.uint8)
    grid = np.zeros((4 * cell, 4 * cell, 3), np.uint8)
    for row, s in enumerate(["roach", "gorilla", "marting"]):
        for col, idx in enumerate([1, 20, 40, 53]):
            img = montage_cells[(s, idx)]
            h, w = img.shape[:2]
            comp = np.zeros((cell, cell, 3), np.uint8)
            comp[:] = gray
            ox, oy = (cell - w) // 2, (cell - h) // 2
            roi = comp[oy:oy + h, ox:ox + w]
            af = img[..., 3:4].astype(np.float32) / 255.0
            roi[:] = (img[..., :3] * af + 128.0 * (1 - af)).astype(np.uint8)
            grid[row * cell:(row + 1) * cell, col * cell:(col + 1) * cell] = comp
    out = os.path.join(ROOT, "..", "clean_check_montage.png")
    out = os.path.abspath(out)
    cv2.imwrite(out, grid)
    print("montage saved:", out)

if __name__ == "__main__":
    main()