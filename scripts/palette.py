"""Re-sample the palette from the source images (prints hex + share).

    uv run scripts/palette.py
"""
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.cluster import KMeans

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "assets" / "source"


def hexs(c) -> str:
    return "#%02X%02X%02X" % tuple(int(v) for v in c)


def clusters(path: Path, k: int = 10) -> None:
    im = Image.open(path).convert("RGB")
    im = im.resize((300, int(300 * im.size[1] / im.size[0])))
    px = np.asarray(im).reshape(-1, 3).astype(float)
    km = KMeans(n_clusters=k, n_init=5, random_state=0).fit(px)
    counts = np.bincount(km.labels_)
    print(f"\n{path.name}")
    for c, n in sorted(zip(km.cluster_centers_, counts), key=lambda x: -x[1]):
        print(f"  {hexs(c)}  {n / len(px) * 100:5.1f}%")


def masked(path: Path, label: str, hue, sat_min, val_min, val_max=255) -> None:
    im = Image.open(path).convert("RGB")
    hsv = np.asarray(im.convert("HSV")).reshape(-1, 3)
    rgb = np.asarray(im).reshape(-1, 3)
    m = (hsv[:, 0] >= hue[0]) & (hsv[:, 0] < hue[1]) & (hsv[:, 1] > sat_min) & (hsv[:, 2] > val_min) & (hsv[:, 2] <= val_max)
    if m.sum():
        print(f"  {label:<28} {hexs(np.median(rgb[m], 0))}  ({m.sum()} px)")


if __name__ == "__main__":
    banner, pfp = SRC / "banner.jpg", SRC / "pfp.jpg"
    clusters(banner)
    clusters(pfp)
    print("\nTargeted samples (PIL HSV, hue 0-255)")
    masked(banner, "banner sky saturated", (135, 160), 180, 150)
    masked(banner, "banner light sky", (130, 155), 90, 220)
    masked(banner, "banner deep blue", (140, 165), 200, 90, 190)
    masked(pfp, "pfp lilac", (150, 200), 60, 120)
    masked(pfp, "pfp flare orange", (8, 25), 150, 220)
