"""Strony PDF jako obrazy (pypdfium2: silnik PDF z Chrome, licencja BSD/Apache)."""
from __future__ import annotations

from pathlib import Path
from threading import RLock

import numpy as np

PDFIUM = RLock()            # biblioteka PDF nie znosi pracy z dwóch wątków naraz


def render_pdf(path: str | Path, dpi: int = 300, pages: int | None = None) -> list[np.ndarray]:
    """Lista obrazów BGR; `pages` = ile pierwszych stron (domyślnie wszystkie)."""
    with PDFIUM:
        return _render(path, dpi, pages)


def _render(path: str | Path, dpi: int, pages: int | None) -> list[np.ndarray]:
    import pypdfium2 as pdfium
    # z pamięci, nie ze ścieżki: polskie litery w nazwie i brak blokady pliku na dysku
    doc = pdfium.PdfDocument(Path(path).read_bytes())
    try:
        out = []
        for i in range(len(doc) if pages is None else min(pages, len(doc))):
            page = doc[i]
            bmp = page.render(scale=dpi / 72, fill_color=(255, 255, 255, 255), rev_byteorder=False)
            img = bmp.to_numpy()
            if img.ndim == 2:
                img = np.repeat(img[:, :, None], 3, axis=2)
            out.append(np.ascontiguousarray(img[:, :, :3]).copy())
            bmp.close()
            page.close()
        return out
    finally:
        doc.close()
