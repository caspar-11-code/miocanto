"""Otwieranie zdjęć. O formacie decyduje zawartość pliku, nie nazwa: telefony i komunikatory zapisują HEIC także jako .jpg."""
from __future__ import annotations

from pathlib import Path

HEIF_BRANDS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"hevm", b"hevs", b"mif1", b"mif2", b"msf1"}


def is_heif(path: str | Path) -> bool:
    """Czy plik jest w środku zdjęciem HEIC/HEIF (nagłówek „ftyp” z marką HEIF)."""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
    except OSError:
        return False
    if head[4:8] != b"ftyp":
        return False
    size = min(int.from_bytes(head[:4], "big"), len(head))
    return head[8:12] in HEIF_BRANDS or any(head[k:k + 4] in HEIF_BRANDS for k in range(16, size - 3, 4))


def open_image(path: str | Path):
    """Zdjęcie jako obraz PIL w RGB, ustawione tak, jak było robione. ValueError z prostym opisem, gdy się nie da."""
    from PIL import Image, ImageOps
    from pi_heif import register_heif_opener
    register_heif_opener()
    Image.MAX_IMAGE_PIXELS = None               # telefony robią zdjęcia po 200 Mpx, a pliki są własne użytkownika
    p = Path(path)
    try:
        with Image.open(p) as im:
            return ImageOps.exif_transpose(im).convert("RGB")
    except FileNotFoundError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Nie udało się otworzyć zdjęcia {p.name}. Plik jest uszkodzony, niepełny albo w innym formacie. "
                         "Prześlij zdjęcie jeszcze raz albo zapisz je jako JPG.") from exc
