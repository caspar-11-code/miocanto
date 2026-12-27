"""Krok 1: strefa przeciągnij-i-upuść + miniatury stron (kolejność przeciąganiem, obrót, kadrowanie)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPushButton, QRubberBand, QVBoxLayout, QWidget)

from ...core.i18n import tr
from ...core.images import is_heif, open_image
from ...core.importer import ALL_EXT, DIGITAL, IMAGES, JSONS
from .. import theme

ROTATABLE = IMAGES - {".pdf"}


def file_filter() -> str:
    return tr("Nuty (*.jpg *.jpeg *.png *.heic *.heif *.hif *.tif *.tiff *.bmp *.webp *.pdf *.musicxml *.xml *.mxl "
              "*.mid *.midi *.mscz *.json);;Wszystkie pliki (*.*)")


def load_qimage(path: str | Path, max_side: int = 0) -> QImage:
    """Obraz z uwzględnieniem EXIF (HEIC przez pi-heif, PDF – pierwsza strona)."""
    p = Path(path)
    ext = p.suffix.lower()
    img = QImage()
    if ext == ".pdf":
        try:
            from ...core.pdfpages import render_pdf
            a = render_pdf(p, dpi=60 if max_side else 150, pages=1)[0]
            img = QImage(a.data, a.shape[1], a.shape[0], a.strides[0], QImage.Format_BGR888).copy()
        except Exception:  # noqa: BLE001
            img = QImage()
    elif ext in IMAGES and not is_heif(p):
        r = QImageReader(str(p))
        r.setAutoTransform(True)
        if max_side:
            sz = r.size()
            if sz.isValid() and max(sz.width(), sz.height()) > max_side:
                sz.scale(max_side, max_side, Qt.KeepAspectRatio)
                r.setScaledSize(sz)
        img = r.read()
    if img.isNull() and ext in ROTATABLE:           # HEIC (także pod nazwą .jpg) i wszystko, czego nie czyta Qt
        try:
            im = open_image(p)
            if max_side:
                im.thumbnail((max_side, max_side))
            img = QImage(im.tobytes("raw", "RGB"), im.width, im.height, 3 * im.width, QImage.Format_RGB888).copy()
        except Exception as exc:  # noqa: BLE001
            logging.getLogger("altextractor").warning("Podgląd %s: %s", p.name, exc.__cause__ or exc)
    if not img.isNull() and max_side and max(img.width(), img.height()) > max_side:
        img = img.scaled(max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return img


@dataclass
class InputFile:
    path: str
    rotation: int = 0                     # 0/90/180/270 (zgodnie z ruchem wskazówek)
    crop: tuple[float, float, float, float] | None = None   # x, y, w, h w ułamkach (po obrocie)
    pages: int = 1
    extra: dict = field(default_factory=dict)

    @property
    def ext(self) -> str:
        return Path(self.path).suffix.lower()

    @property
    def is_image(self) -> bool:
        return self.ext in ROTATABLE

    def modified(self) -> bool:
        return bool(self.rotation % 360 or self.crop)

    def export(self, dst_dir: Path) -> Path:
        """Zapisz obraz z obrotem/kadrowaniem do folderu projektu (oryginał użytkownika nietknięty)."""
        src = Path(self.path)
        img = load_qimage(src)
        if self.rotation % 360:
            img = img.transformed(QTransform().rotate(self.rotation), Qt.SmoothTransformation)
        if self.crop:
            x, y, w, h = self.crop
            img = img.copy(QRect(int(x * img.width()), int(y * img.height()), int(w * img.width()),
                                 int(h * img.height())))
        dst_dir.mkdir(parents=True, exist_ok=True)
        out = dst_dir / f"{src.stem}_popr.png"
        img.save(str(out))
        return out


class CropDialog(QDialog):
    def __init__(self, img: QImage, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Kadrowanie – zaznacz myszą obszar z nutami"))
        self.src = img
        scr = parent.screen().availableGeometry() if parent else QRect(0, 0, 1200, 900)
        self.pix = QPixmap.fromImage(img).scaled(int(scr.width() * 0.7), int(scr.height() * 0.75),
                                                 Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.label = QLabel()
        self.label.setPixmap(self.pix)
        self.label.setFixedSize(self.pix.size())
        self.band = QRubberBand(QRubberBand.Rectangle, self.label)
        self.origin = QPoint()
        self.rect = QRect()
        self.label.mousePressEvent = self._press
        self.label.mouseMoveEvent = self._move
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("Przeciągnij myszą prostokąt wokół nut. „Bez kadrowania” przywraca całe zdjęcie.")))
        lay.addWidget(self.label, 0, Qt.AlignCenter)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Reset)
        bb.button(QDialogButtonBox.Ok).setText(tr("Kadruj"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("Anuluj"))
        bb.button(QDialogButtonBox.Reset).setText(tr("Bez kadrowania"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.Reset).clicked.connect(self._reset)
        lay.addWidget(bb)
        self.reset = False

    def _press(self, e):
        self.origin = e.position().toPoint()
        self.band.setGeometry(QRect(self.origin, QSize()))
        self.band.show()

    def _move(self, e):
        self.rect = QRect(self.origin, e.position().toPoint()).normalized().intersected(self.label.rect())
        self.band.setGeometry(self.rect)

    def _reset(self):
        self.reset = True
        self.accept()

    def result_crop(self):
        if self.reset or self.rect.width() < 20 or self.rect.height() < 20:
            return None
        w, h = self.pix.width(), self.pix.height()
        r = self.rect
        return (r.x() / w, r.y() / h, r.width() / w, r.height() / h)


def dropped_paths(parent: QWidget, mime) -> list[str]:
    """Pliki upuszczone na okno. Zdjęcie przeciągnięte prosto z podłączonego telefonu nie ma ścieżki na dysku."""
    paths = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
    if not paths:
        QMessageBox.information(parent.window(), tr("Pliki"), tr(
            "Tych plików nie ma jeszcze na komputerze. Skopiuj je najpierw z telefonu, na przykład na pulpit, i przeciągnij stamtąd."))
    return paths


class DropZone(QFrame):
    """Duża strefa upuszczania + lista miniatur."""
    filesChanged = Signal()
    exampleRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setObjectName("card")
        self.files: list[InputFile] = []
        self._previews: dict[tuple, QImage] = {}     # podgląd HEIC trwa prawie sekundę, więc każdy plik czytamy raz
        self._hover = False

        self.hint = QLabel("")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setObjectName("h2")
        self.pick = QPushButton("")
        self.pick.clicked.connect(self.choose)
        self.clear_btn = QPushButton(tr("Usuń wszystkie"))
        self.clear_btn.clicked.connect(self.clear)

        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(150, 200))
        self.list.setGridSize(QSize(176, 246))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Snap)
        self.list.setDragDropMode(QListWidget.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemDoubleClicked.connect(lambda it: self._crop(it))
        self.list.model().rowsMoved.connect(self._reordered)
        self.list.setMinimumHeight(260)
        self.list.hide()

        top = QHBoxLayout()
        top.addStretch(1)
        top.addWidget(self.pick)
        top.addWidget(self.clear_btn)
        top.addStretch(1)
        self.tip = QLabel(tr("Zła kolejność? Przeciągnij stronę myszą. Prawy przycisk myszy na stronie: obróć, przytnij, usuń."))
        self.photo_tip = QLabel(tr("Dobre zdjęcie to połowa sukcesu: kartka leży płasko, cała strona w kadrze, równe światło, bez cienia ręki.\n"
                                   "Masz nuty w programie takim jak MuseScore, Sibelius lub Finale? Zapisz je jako MusicXML i dodaj ten plik."))
        for lab in (self.tip, self.photo_tip):
            lab.setProperty("muted", True)
            lab.setAlignment(Qt.AlignCenter)
            lab.setWordWrap(True)
        self.example = QPushButton(tr("Nie masz nut pod ręką? Wypróbuj program na kolędzie „Cicha noc”"))
        self.example.setObjectName("link")
        self.example.clicked.connect(self.exampleRequested)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.addStretch(1)
        lay.addWidget(self.hint)
        lay.addSpacing(10)
        lay.addLayout(top)
        lay.addWidget(self.list, 5)
        lay.addWidget(self.tip)
        lay.addSpacing(14)
        lay.addWidget(self.photo_tip)
        lay.addSpacing(6)
        lay.addWidget(self.example, 0, Qt.AlignCenter)
        lay.addStretch(1)
        self._rebuild()

    # ------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hover = True
            self.update()

    def dragLeaveEvent(self, e):
        self._hover = False
        self.update()

    def dropEvent(self, e):
        self._hover = False
        self.add_files(dropped_paths(self, e.mimeData()))
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        c = theme.colors()
        p = QPainter(self)
        pen = QPen(Qt.DashLine)
        pen.setColor(Qt.white if self._hover else Qt.gray)
        from PySide6.QtGui import QColor
        pen.setColor(QColor(c["accent2"] if self._hover else c["border"]))
        pen.setWidth(3 if self._hover else 2)
        p.setPen(pen)
        p.drawRoundedRect(self.rect().adjusted(8, 8, -8, -8), 12, 12)

    # ------------------------------------------------------------ pliki
    def choose(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Wybierz pliki z nutami"), "", file_filter())
        self.add_files(paths)

    def add_files(self, paths: list[str]):
        added, skipped = 0, []
        for p in paths:
            pp = Path(p)
            if pp.is_dir():
                self.add_files([str(x) for x in sorted(pp.iterdir()) if x.suffix.lower() in ALL_EXT])
                continue
            if pp.suffix.lower() not in ALL_EXT:
                skipped.append(pp.name)
                continue
            if any(Path(f.path) == pp for f in self.files):
                continue
            self.files.append(InputFile(str(pp)))
            added += 1
        if added:
            self._rebuild()
            self.filesChanged.emit()
        if skipped:
            QMessageBox.information(self.window(), tr("Pliki"), tr(
                "Tych plików program nie otwiera: {0}\n\nDodaj zdjęcia (JPG, HEIC, PNG), PDF albo plik z programu do nut "
                "(MusicXML, MIDI).").format(", ".join(skipped[:5]) + ("…" if len(skipped) > 5 else "")))

    def clear(self):
        self.files = []
        self._previews.clear()
        self._rebuild()
        self.filesChanged.emit()

    def paths(self) -> list[str]:
        return [f.path for f in self.files]

    def _preview(self, path: str) -> QImage:
        try:
            st = Path(path).stat()
            key = (path, st.st_mtime_ns, st.st_size)
        except OSError:
            return QImage()
        if key not in self._previews:
            self._previews[key] = load_qimage(path, 400)
        return self._previews[key]

    def _thumb(self, f: InputFile) -> QPixmap:
        if f.ext in IMAGES:
            img = self._preview(f.path)
            if not img.isNull():
                if f.rotation % 360:
                    img = img.transformed(QTransform().rotate(f.rotation))
                if f.crop:
                    x, y, w, h = f.crop
                    img = img.copy(QRect(int(x * img.width()), int(y * img.height()), int(w * img.width()),
                                         int(h * img.height())))
                return QPixmap.fromImage(img).scaled(150, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm = QPixmap(150, 200)
        pm.fill(Qt.white)
        p = QPainter(pm)
        p.setPen(Qt.darkGray)
        f2 = p.font()
        f2.setPointSize(26)
        p.setFont(f2)
        label = {**{e: "MusicXML" for e in (".musicxml", ".xml", ".mxl")}, ".mid": "MIDI", ".midi": "MIDI",
                 ".mscz": "MuseScore", ".json": "JSON"}.get(f.ext, f.ext)
        p.drawText(pm.rect().adjusted(0, -30, 0, 0), Qt.AlignCenter, "♫")
        f2.setPointSize(12)
        p.setFont(f2)
        p.drawText(pm.rect().adjusted(0, 70, 0, 0), Qt.AlignCenter, label)
        p.end()
        return pm

    def _rebuild(self):
        self.list.clear()
        for k, f in enumerate(self.files):
            it = QListWidgetItem(self._thumb(f), f"{k + 1}. {Path(f.path).name}")
            it.setData(Qt.UserRole, k)
            it.setToolTip(f.path)
            self.list.addItem(it)
        has = bool(self.files)
        self.list.setVisible(has)
        self.tip.setVisible(has)
        self.clear_btn.setVisible(has)
        for w in (self.photo_tip, self.example):
            w.setVisible(not has)
        self.hint.setText(tr("Dodaj następne strony albo kliknij „Odczytaj nuty”") if has else
                          tr("Przeciągnij tutaj zdjęcia nut albo plik PDF"))
        self.pick.setText(tr("Dodaj następną stronę…") if has else tr("Wybierz zdjęcia lub PDF…"))
        self.pick.setObjectName("" if has else "primary")     # po dodaniu stron główny jest już „Odczytaj nuty”
        self.pick.style().unpolish(self.pick)
        self.pick.style().polish(self.pick)

    def _reordered(self, *a):
        order = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        self.files = [self.files[k] for k in order]
        self._rebuild()
        self.filesChanged.emit()

    def _selected(self) -> list[int]:
        return sorted(it.data(Qt.UserRole) for it in self.list.selectedItems())

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if not it:
            return
        k = it.data(Qt.UserRole)
        f = self.files[k]
        m = QMenu(self)
        a_l = m.addAction(tr("⟲  Obróć w lewo"))
        a_r = m.addAction(tr("⟳  Obróć w prawo"))
        a_c = m.addAction(tr("✂  Kadruj…"))
        for a in (a_l, a_r, a_c):
            a.setEnabled(f.is_image)
        m.addSeparator()
        a_up = m.addAction(tr("◀  Przesuń wcześniej"))
        a_dn = m.addAction(tr("▶  Przesuń później"))
        a_del = m.addAction(tr("🗑  Usuń z listy"))
        act = m.exec(self.list.mapToGlobal(pos))
        sel = self._selected() or [k]
        if act == a_l or act == a_r:
            for j in sel:
                if self.files[j].is_image:
                    self.files[j].rotation = (self.files[j].rotation + (-90 if act == a_l else 90)) % 360
                    self.files[j].crop = None
        elif act == a_c:
            self._crop(it)
            return
        elif act == a_up and k > 0:
            self.files[k - 1], self.files[k] = self.files[k], self.files[k - 1]
        elif act == a_dn and k < len(self.files) - 1:
            self.files[k + 1], self.files[k] = self.files[k], self.files[k + 1]
        elif act == a_del:
            self.files = [f for j, f in enumerate(self.files) if j not in sel]
        else:
            return
        self._rebuild()
        self.filesChanged.emit()

    def _crop(self, it):
        f = self.files[it.data(Qt.UserRole)]
        if not f.is_image:
            return
        img = load_qimage(f.path, 2000)
        if f.rotation % 360:
            img = img.transformed(QTransform().rotate(f.rotation))
        dlg = CropDialog(img, self.window())
        if dlg.exec():
            f.crop = dlg.result_crop()
            self._rebuild()
            self.filesChanged.emit()

    def export_for_project(self, tmp_dir: Path) -> list[str]:
        """Ścieżki do skopiowania do projektu – obrazy z obrotem/kadrowaniem zapisane jako PNG."""
        out = []
        for f in self.files:
            out.append(str(f.export(tmp_dir)) if f.is_image and f.modified() else f.path)
        return out

    def kinds(self) -> set[str]:
        k = set()
        for f in self.files:
            k.add("digital" if f.ext in DIGITAL else "json" if f.ext in JSONS else "images")
        return k
