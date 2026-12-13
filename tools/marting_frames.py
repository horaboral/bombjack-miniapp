"""Marting boss sprites: resample the 56-frame bear composite (v09 final) to the
game's 53-frame contract (assets/final_small/marting/f_001..f_053.png).
Union-bbox crop so every frame shares one canvas (no scale/position jitter)."""
import os, math
import numpy as np
from PIL import Image

WS = r"D:\dsh workspace\dsh test project"
SRC = os.path.join(WS, "bear_prep", "sam_frames8")
OUT = os.path.join(WS, "assets", "final_small", "marting")
os.makedirs(OUT, exist_ok=True)

files = sorted(f for f in os.listdir(SRC) if f.endswith(".png"))
imgs = [Image.open(os.path.join(SRC, f)).convert("RGBA") for f in files]
N = len(imgs)
print(f"source frames: {N}")

# union alpha bbox across all frames (stable canvas)
x0 = y0 = 10 ** 9
x1 = y1 = -1
for im in imgs:
    a = np.array(im)[..., 3]
    ys, xs = np.where(a > 40)
    if len(xs) == 0:
        continue
    x0, x1 = min(x0, xs.min()), max(x1, xs.max())
    y0, y1 = min(y0, ys.min()), max(y1, ys.max())
bw, bh = x1 - x0 + 1, y1 - y0 + 1
print(f"union bbox: {bw}x{bh} aspect={bw/bh:.3f}")

# target canvas: fit in 150x150, keep aspect
scale = 150 / max(bw, bh)
cw, ch = max(1, round(bw * scale)), max(1, round(bh * scale))
print(f"canvas: {cw}x{ch}")

# resample 56 -> 53 (chronological, endpoints included)
idx = [round(i * (N - 1) / 52) for i in range(53)]
total = 0
for i, si in enumerate(idx):
    fr = imgs[si].crop((x0, y0, x1 + 1, y1 + 1)).resize((cw, ch), Image.LANCZOS)
    p = os.path.join(OUT, f"f_{i+1:03d}.png")
    fr.save(p, optimize=True)
    total += os.path.getsize(p)
print(f"wrote 53 frames, {total/1024:.0f} KB total, canvas {cw}x{ch}")

# preview montage on checkerboard
cell = 96
cols, rows = 8, 7
mont = Image.new("RGBA", (cols * cell, rows * cell))
mg = Image.new("RGBA", mont.size, (0, 0, 0, 0))
d = Image.new("RGB", mont.size)
px = d.load()
for yy in range(rows * cell):
    for xx in range(cols * cell):
        v = 200 if ((xx // 12 + yy // 12) % 2) else 120
        px[xx, yy] = (v, v, v)
for i in range(53):
    fr = Image.open(os.path.join(OUT, f"f_{i+1:03d}.png")).resize((cell, cell), Image.LANCZOS)
    cx, cy = (i % cols) * cell, (i // cols) * cell
    bg = d.crop((cx, cy, cx + cell, cy + cell)).convert("RGBA")
    bg.alpha_composite(fr, (0, 0))
    mont.paste(bg, (cx, cy))
mont.save(os.path.join(WS, "assets", "final_small", "marting_preview.png"))
print("wrote marting_preview.png")