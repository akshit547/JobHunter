"""Draw the JobPilot app icon (a paper plane on a gradient) as PNGs for the PWA manifest."""
from pathlib import Path
from PIL import Image, ImageDraw

out = Path(__file__).resolve().parent.parent / "static" / "icons"
out.mkdir(parents=True, exist_ok=True)
for size in (192, 512):
    img = Image.new("RGB", (size, size), (15, 17, 26))
    d = ImageDraw.Draw(img)
    for y in range(size):  # vertical gradient teal -> violet
        t = y / size
        d.line([(0, y), (size, y)], fill=(int(20 + 90 * t), int(184 - 90 * t), int(166 + 60 * t)))
    s = size / 100
    d.polygon([(22 * s, 50 * s), (80 * s, 24 * s), (60 * s, 78 * s), (48 * s, 56 * s)], fill=(250, 250, 252))
    d.polygon([(48 * s, 56 * s), (80 * s, 24 * s), (52 * s, 70 * s)], fill=(200, 205, 220))
    img.save(out / f"icon-{size}.png")
print("icons written")
