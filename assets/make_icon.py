"""Generates assets/voicetyper.ico -- a dark rounded tile with a white waveform,
matching the app's overlay pill theme. Run once: python assets/make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "voicetyper.ico"

BG = (28, 28, 30, 255)      # #1c1c1e, same dark as the overlay pill
BAR = (242, 242, 247, 255)  # #f2f2f7


def render(size: int) -> Image.Image:
    # Supersample for smooth edges, then downscale.
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    radius = int(s * 0.24)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=radius, fill=BG)

    # A symmetric waveform: 5 bars, tall in the middle.
    heights = [0.28, 0.55, 0.82, 0.55, 0.28]
    n = len(heights)
    bar_w = s * 0.10
    gap = (s - n * bar_w) / (n + 1)
    cy = s / 2
    r = bar_w / 2
    for i, h in enumerate(heights):
        x = gap + i * (bar_w + gap)
        half = (s * h) / 2
        d.rounded_rectangle([x, cy - half, x + bar_w, cy + half], radius=r, fill=BAR)

    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    # PIL builds the multi-size ICO by downscaling one base image to each size,
    # so render the largest and let it resize down.
    base = render(256)
    base.save(OUT, format="ICO", sizes=sizes)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
