"""Final verification: per set, 53 files, dims, border-ring opaque sum, coverage."""
import cv2, numpy as np, os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "final_small")
for s in ["roach", "gorilla", "vulture", "marting"]:
    d = os.path.join(ROOT, s)
    files = sorted(f for f in os.listdir(d) if f.endswith(".png"))
    ring_tot = 0
    covs = []
    dims = set()
    for f in files:
        img = cv2.imread(os.path.join(d, f), cv2.IMREAD_UNCHANGED)
        h, w = img.shape[:2]
        dims.add((w, h))
        r = np.zeros((h, w), bool); r[0, :] = r[-1, :] = r[:, 0] = r[:, -1] = True
        ring_tot += int((r & (img[..., 3] > 0)).sum())
        covs.append((img[..., 3] > 0).mean())
    print(f"{s:8s} files={len(files)} dims={dims} ring_opaque_sum={ring_tot} "
          f"coverage_mean={np.mean(covs)*100:.2f}%")