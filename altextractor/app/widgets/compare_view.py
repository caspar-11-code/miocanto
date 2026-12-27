"""Lewa strona kroku „Sprawdź”: zdjęcie strony (po obróbce) z ramkami taktów.
Kliknięcie taktu w nutach podświetla ten sam fragment na zdjęciu i odwrotnie."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView,
                               QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from ...core.i18n import tr
from .. import theme


def measure_boxes(image: Path) -> list[tuple[int, int, int, int]]:
    """Ramki taktów w kolejności czytania (z pamięci podręcznej obok obrazu)."""
    from ...omr.boxes import boxes_file
    exact = boxes_file(image)                    # z położenia nut (homr) – dokładne
    cache = exact if exact.exists() else image.with_suffix(".takty.json")
    if cache.exists() and cache.stat().st_mtime >= image.stat().st_mtime:
        try:
            return [tuple(b) for b in json.loads(cache.read_text(encoding="utf-8"))]
        except (OSError, ValueError):
            pass
    cache = image.with_suffix(".takty.json")
    import cv2
    import numpy as np
    from ...omr.staves import analyze_page
    data = np.fromfile(str(image), dtype=np.uint8)
    gray = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    boxes: list[tuple[int, int, int, int]] = []
    try:
        for sysm in analyze_page(gray):
            boxes.extend(tuple(int(v) for v in b) for b in sysm.measure_boxes())
    except Exception:  # noqa: BLE001 – bez ramek widok i tak pokazuje zdjęcie
        boxes = []
    try:
        cache.write_text(json.dumps(boxes), encoding="utf-8")
    except OSError:
        pass
    return boxes


class _View(QGraphicsView):
    clicked = Signal(float, float)
    resized = Signal()
    zoomed = Signal()

    def __init__(self, scene):
        super().__init__(scene)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self._press = None

    def wheelEvent(self, e):
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.scale(f, f)
        self.zoomed.emit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.resized.emit()

    def mousePressEvent(self, e):
        self._press = e.position()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self._press is not None and (e.position() - self._press).manhattanLength() < 5:
            p = self.mapToScene(e.position().toPoint())
            self.clicked.emit(p.x(), p.y())
        self._press = None


class ComparePanel(QWidget):
    measureClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = QGraphicsScene(self)
        self.view = _View(self.scene)
        self.view.clicked.connect(self._clicked)
        self.mode: str | None = "music"      # "music" = nuty na szerokość okna, "page" = cała strona, None = powiększenie z myszy
        self.view.resized.connect(self.fit)
        self.view.zoomed.connect(lambda: self._set_mode(None))
        self.pages: list[dict] = []          # {"image": Path, "range": (a, b)}
        self.page = -1
        self.items: list[tuple[QGraphicsRectItem, int]] = []
        self.flags: dict[int, str] = {}
        self.current = None
        self.label = QLabel(tr("Zdjęcie oryginału"))
        self.label.setProperty("muted", True)
        self.prev_btn = QPushButton("◀")
        self.next_btn = QPushButton("▶")
        self.fit_btn = QPushButton(tr("Cała strona"))
        for b in (self.prev_btn, self.next_btn):
            b.setFixedWidth(36)
        self.prev_btn.clicked.connect(lambda: self.show_page(self.page - 1))
        self.next_btn.clicked.connect(lambda: self.show_page(self.page + 1))
        self.fit_btn.clicked.connect(self._toggle_fit)
        top = QHBoxLayout()
        top.addWidget(self.label, 1)
        top.addWidget(self.prev_btn)
        top.addWidget(self.next_btn)
        top.addWidget(self.fit_btn)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 10, 0)
        lay.addLayout(top)
        lay.addWidget(self.view, 1)
        self.empty = QLabel(tr("Brak zdjęcia – nuty wczytano z pliku cyfrowego\n(MusicXML / MIDI / JSON)."))
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setProperty("muted", True)
        lay.addWidget(self.empty, 1)
        self.empty.hide()

    def set_pages(self, pages: list[dict], flags: dict[int, str] | None = None) -> None:
        self.pages = [p for p in pages if p.get("image") and Path(p["image"]).exists()]
        self.flags = flags or {}
        self.page = -1
        self._set_mode("music")
        has = bool(self.pages)
        self.view.setVisible(has)
        self.empty.setVisible(not has)
        for b in (self.prev_btn, self.next_btn, self.fit_btn):
            b.setEnabled(has)
        if has:
            self.show_page(0)
        else:
            self.scene.clear()
            self.label.setText(tr("Zdjęcie oryginału"))

    def set_flags(self, flags: dict[int, str]) -> None:
        self.flags = flags
        self._paint_boxes()

    def page_of(self, mi: int) -> int:
        for k, p in enumerate(self.pages):
            a, b = p.get("range", (0, -1))
            if a <= mi <= b:
                return k
        return -1

    def show_page(self, k: int) -> None:
        if not self.pages or not (0 <= k < len(self.pages)) or k == self.page:
            return
        self.page = k
        p = self.pages[k]
        self.scene.clear()
        self.items = []
        pm = QPixmap(str(p["image"]))
        self.scene.addPixmap(pm)
        self.scene.setSceneRect(QRectF(pm.rect()))
        a, b = p.get("range", (0, -1))
        count = max(0, b - a + 1)
        boxes = measure_boxes(Path(p["image"]))
        exact = len(boxes) == count
        for j, box in enumerate(boxes):
            if count == 0:
                break
            mi = a + (j if exact else min(count - 1, int(j * count / len(boxes))))
            x0, y0, x1, y1 = box
            it = QGraphicsRectItem(QRectF(x0, y0, x1 - x0, y1 - y0))
            it.setZValue(1)
            self.scene.addItem(it)
            self.items.append((it, mi))
        self._paint_boxes()
        note = "" if exact or not boxes else tr("  (ramki przybliżone)")
        self.label.setText(tr(f"Strona {k + 1} z {len(self.pages)}") + note)
        self.prev_btn.setEnabled(k > 0)
        self.next_btn.setEnabled(k < len(self.pages) - 1)
        self.fit()

    def _paint_boxes(self) -> None:
        c = theme.colors()
        for it, mi in self.items:
            fl = self.flags.get(mi)
            if mi == self.current:
                it.setPen(QPen(QColor(c["sel"]), 6))
                it.setBrush(QBrush(QColor(41, 98, 255, 50)))
            elif fl == "low":
                it.setPen(QPen(QColor(c["danger"]), 3))
                it.setBrush(QBrush(QColor(239, 83, 80, 35)))
            elif fl == "medium":
                it.setPen(QPen(QColor(c["warn"]), 3))
                it.setBrush(QBrush(QColor(255, 179, 0, 30)))
            else:
                it.setPen(QPen(QColor(0, 150, 136, 120), 2))
                it.setBrush(Qt.NoBrush)

    def _set_mode(self, mode: str | None) -> None:
        self.mode = mode
        self.fit_btn.setText(tr("Cała strona") if mode == "music" else tr("Większe nuty"))

    def _toggle_fit(self) -> None:
        self._set_mode("page" if self.mode == "music" else "music")
        self.fit()

    def _music_rect(self) -> QRectF:
        """Obszar z nutami (bez pustych marginesów zdjęcia)."""
        r = QRectF()
        for it, _mi in self.items:
            r = r.united(it.rect())
        m = r.width() * 0.05
        return r.adjusted(-m, -m, m, m).intersected(self.scene.sceneRect()) if not r.isEmpty() else self.scene.sceneRect()

    def fit(self) -> None:
        if not self.scene.items() or self.mode is None:
            return
        if self.mode == "page":
            self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)
            return
        r = self._music_rect()
        self.view.resetTransform()
        k = max(1, self.view.viewport().width() - 4) / max(1.0, r.width())
        self.view.scale(k, k)
        h = self.view.viewport().height() / k
        self.view.centerOn(r.center().x(), r.center().y() if r.height() <= h else r.top() + h / 2)
        if self.current is not None:
            self._reveal(self.current)

    def _reveal(self, mi: int) -> None:
        for it, m in self.items:
            if m == mi:
                r = it.rect()
                vis = self.view.mapToScene(self.view.viewport().rect()).boundingRect()
                if not vis.contains(r):
                    x = vis.center().x() if vis.left() <= r.left() and r.right() <= vis.right() else r.center().x()
                    self.view.centerOn(x, r.center().y())
                break

    def show_measure(self, mi: int) -> None:
        self.current = mi
        k = self.page_of(mi)
        if k < 0:
            return
        if k != self.page:
            self.show_page(k)
        self._paint_boxes()
        self._reveal(mi)

    def _clicked(self, x: float, y: float) -> None:
        for it, mi in self.items:
            if it.rect().contains(x, y):
                self.measureClicked.emit(mi)
                return
