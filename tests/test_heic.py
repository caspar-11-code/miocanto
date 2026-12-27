"""Zdjęcia HEIC z telefonu: odczyt, obrót, podgląd, pliki HEIC z nazwą .jpg (i odwrotnie), zrozumiałe komunikaty.
`tests/public/page1.heic` to ta sama strona co `page1.jpg`, zapisana bokiem z obrotem w pliku, jak robią to telefony."""
import shutil
from pathlib import Path

import numpy as np
import pytest

from altextractor.core import i18n
from altextractor.core.images import is_heif
from altextractor.omr.preprocess import load_pages
from tests.test_gui import app  # noqa: F401  (fixture)

PUB = Path(__file__).parent / "public"
HEIC, JPG = PUB / "page1.heic", PUB / "page1.jpg"


def like_jpg(img: np.ndarray) -> bool:
    import cv2
    a = load_pages(JPG)[0]
    if (img.shape[0] > img.shape[1]) != (a.shape[0] > a.shape[1]):
        return False
    a, b = (cv2.resize(x, (200, 182), interpolation=cv2.INTER_AREA).astype(int) for x in (a, img))
    return float(np.abs(a - b).mean()) < 6          # małe obrazki: bez ziarna zdjęcia; obrócone o 180° dają ok. 37


@pytest.mark.parametrize("name", ["IMG_0001.HEIC", "IMG_0001.heif", "zdjęcie z telefonu.jpg", "IMG_0001.png"])
def test_heic_is_read_whatever_its_name(tmp_path, name):
    p = tmp_path / name
    shutil.copyfile(HEIC, p)
    assert is_heif(p) and not is_heif(JPG)
    assert like_jpg(load_pages(p)[0]), "zdjęcie ma stać prosto i wyglądać jak oryginał"


def test_jpg_named_heic(tmp_path):
    p = tmp_path / "IMG_0002.heic"
    shutil.copyfile(JPG, p)
    assert like_jpg(load_pages(p)[0])


@pytest.mark.parametrize("name,data", [("a.heic", HEIC.read_bytes()[:3000]), ("b.jpg", b"to nie jest obraz"), ("c.heic", b"")])
def test_broken_photo_gives_a_plain_message(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    with pytest.raises(ValueError, match=f"Nie udało się otworzyć zdjęcia {name}"):
        load_pages(p)


def test_preview_and_messages_in_the_window(app, tmp_path, monkeypatch):  # noqa: F811
    from PySide6.QtCore import QMimeData, QUrl
    from altextractor.app.widgets import dropzone as dz
    i18n.set_language("pl")
    said, loads = [], []
    monkeypatch.setattr(dz.QMessageBox, "information", lambda *a: said.append(a[2]))
    real = dz.load_qimage
    monkeypatch.setattr(dz, "load_qimage", lambda *a: loads.append(a[0]) or real(*a))
    for n in ("1.heic", "2.jpg"):
        shutil.copyfile(HEIC, tmp_path / n)
    (tmp_path / "film.mov").write_bytes(b"x")
    d = dz.DropZone()
    d.add_files([str(tmp_path / n) for n in ("1.heic", "2.jpg", "film.mov")])
    assert [Path(p).name for p in d.paths()] == ["1.heic", "2.jpg"]
    assert len(said) == 1 and "film.mov" in said[0]
    for p in d.paths():
        img = real(p, 400)
        assert not img.isNull() and img.width() == 400 > img.height(), "strona testowa jest pozioma"
    d.files[0].rotation = 90
    d._rebuild()
    assert len(loads) == 2, "podgląd każdego zdjęcia wczytany tylko raz"
    out = d.files[0].export(tmp_path / "wy")
    assert load_pages(out)[0].shape[0] > load_pages(out)[0].shape[1], "obrócone zdjęcie HEIC trafia do projektu"

    phone = QMimeData()                                     # przeciągnięte prosto z podłączonego telefonu
    phone.setUrls([QUrl("mtp://telefon/DCIM/IMG_0001.HEIC")])
    assert dz.dropped_paths(d, phone) == [] and "Skopiuj je najpierw" in said[-1]
    i18n.set_language(None)
