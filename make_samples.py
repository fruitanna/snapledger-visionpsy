#!/usr/bin/env python3
"""Render the 3 synthetic receipt samples as PNGs (no real personal data).
receipt3 gets a fold shadow + blur over the total: the required tricky case."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).parent


def render(txt: Path, png: Path, tricky: bool = False) -> None:
    lines = txt.read_text(encoding="utf-8").splitlines()
    img = Image.new("RGB", (420, 60 + 34 * len(lines)), "white")
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        d.text((30, 30 + 34 * i), ln, fill="black")
    if tricky:  # fold shadow across the TOTAL line + overall blur
        y = 30 + 34 * (len(lines) - 1)
        d.rectangle([0, y - 4, 420, y + 26], fill=(90, 90, 90))
        d.text((30, y), lines[-1], fill=(160, 160, 160))
        img = img.filter(ImageFilter.GaussianBlur(1.6))
    img.save(png)
    print("wrote", png)


if __name__ == "__main__":
    for name in ("receipt1_grocery", "receipt2_cafe", "receipt3_tricky"):
        render(HERE / "samples" / f"{name}.txt",
               HERE / "samples" / f"{name}.png",
               tricky=name.endswith("tricky"))
