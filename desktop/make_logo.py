"""Draw the Line logo: one swirly ink line (a stroke with a single loop) on a white rounded square.
Writes desktop/assets/line.png (1024 px) and desktop/assets/line.ico (16-256 px).
  python desktop/make_logo.py"""
import math
import pathlib

from PIL import Image, ImageDraw

OUT = pathlib.Path(__file__).resolve().parent / "assets"
OUT.mkdir(exist_ok=True)
S = 4096                      # drawn 4x larger, then scaled down for smooth edges
INK, WHITE = (26, 23, 20, 255), (255, 255, 255, 255)


def path(n=2400):
    """One horizontal pen line with a single loop in the middle (a prolate cycloid over one period, flat tails)."""
    a, b = 1.0, 2.3
    pts = []
    tail = 2.2                                       # straight lead-in and lead-out, in curve units
    x0, y0 = a * -math.pi - b * math.sin(-math.pi), -(a - b * math.cos(-math.pi))
    for i in range(300):
        pts.append((x0 - tail + tail * i / 300, y0))
    for i in range(n):
        t = -math.pi + 2 * math.pi * i / (n - 1)
        pts.append((a * t - b * math.sin(t), -(a - b * math.cos(t))))
    x1 = pts[-1][0]
    for i in range(1, 301):
        pts.append((x1 + tail * i / 300, y0))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    k = 0.76 * S / (max(xs) - min(xs))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return [(S / 2 + (x - cx) * k, S / 2 + (y - cy) * k) for x, y in pts]


img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=WHITE)
pts = path()
r = S * 0.032
for i, (x, y) in enumerate(pts):              # a stroke that tapers a little at both ends, like a pen line
    f = min(1.0, i / 120, (len(pts) - 1 - i) / 120) ** 0.5
    rr = r * (0.45 + 0.55 * f)
    d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=INK)

big = img.resize((1024, 1024), Image.LANCZOS)
big.save(OUT / "line.png")
big.save(OUT / "line.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("wrote", OUT / "line.png", OUT / "line.ico")
