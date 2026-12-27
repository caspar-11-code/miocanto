"""Generuje ikonę programu: altextractor/app/theme/icon.ico (+ icon.png). Uruchamiane przez build.ps1.
Znak MioCanto: fermata (łuk z kropką) – „zatrzymaj się na swoim głosie” – bursztyn na burgundzie."""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "altextractor" / "app" / "theme"
BURGUNDY, AMBER = (77, 13, 44, 255), (255, 180, 84, 255)


def draw(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * 0.22), fill=BURGUNDY)
    # łuk: zewnętrzne koło minus niższa, węższa elipsa (gruby u góry, cienki na końcach)
    cx, base, r = size * 0.5, size * 0.66, size * 0.36
    arc = Image.new("L", (size, size), 0)
    a = ImageDraw.Draw(arc)
    a.ellipse([cx - r, base - r, cx + r, base + r], fill=255)
    rx, ry = r * 0.80, r * 0.72
    a.ellipse([cx - rx, base - ry, cx + rx, base + ry], fill=0)
    a.rectangle([0, base, size, size], fill=0)
    img.paste(Image.new("RGBA", (size, size), AMBER), (0, 0), arc)
    dot = size * 0.095
    cy = base - dot * 0.75
    d.ellipse([cx - dot, cy - dot, cx + dot, cy + dot], fill=AMBER)
    return img


def main() -> None:
    img = draw()
    img.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    img.resize((256, 256), Image.LANCZOS).save(OUT / "icon.ico", sizes=[(s, s) for s in sizes],
                                               append_images=[img.resize((s, s), Image.LANCZOS) for s in sizes])
    print(OUT / "icon.ico")


if __name__ == "__main__":
    main()
