"""Okno „Odczyt przez asystenta AI” (spec p. 4): przez czat dowolnego asystenta (kopiuj/wklej) albo automatycznie
przez API Claude, oraz zakładka „Asystent AI” w ustawieniach."""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QMimeData, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QWidget)

from ..core.i18n import dec, tr
from ..hybrid import api_client
from ..hybrid.json_import import JSONImportError, check, extract_json, finalize, merge_fix, normalize
from ..hybrid.overlay import CLAUDE, OTHERS, build_images
from ..hybrid.prompt_builder import build_prompt, continue_prompt, correction_prompt, default_prompt, tips_chat
from .widgets.choice_hint import with_hint
from .worker import Runner, Task

# asystent → (nazwa, strona czatu, limity obrazów); „other” = dowolny inny, który przyjmuje obrazy
ASSISTANTS = {
    "claude": ("Claude", "https://claude.ai/new", CLAUDE),
    "chatgpt": ("ChatGPT", "https://chatgpt.com/", OTHERS),
    "gemini": ("Gemini", "https://gemini.google.com/app", OTHERS),
    "other": ("inny", "", OTHERS),
}


def efforts() -> dict[str, str]:
    return {"medium": tr("średnia – wyraźne nuty, szybciej i taniej"), "high": tr("wysoka – większość kartek (zalecana)"),
            "xhigh": tr("bardzo wysoka – gdy wysoka się myli, wolniej i drożej")}


def model_hints() -> dict[str, str]:
    return {k: tr(v) for k, v in api_client.MODEL_HINTS.items()}


def _muted(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setProperty("muted", True)
    lab.setWordWrap(True)
    return lab


class HybridDialog(QDialog):
    def __init__(self, project, piece, settings: dict, parent=None):
        super().__init__(parent)
        self.project, self.settings = project, settings
        self.omr_piece = piece
        self.images: list = []
        self.prompt = ""
        self.work: dict | None = None        # odczyt Claude (format wewnętrzny, przed finalize)
        self.problems: list = []
        self.result_piece: dict | None = None
        self.runner = Runner(self)
        self.setWindowTitle(tr("Odczyt przez asystenta AI"))
        self.resize(1100, 800)
        self._build()
        self._prepare()

    # ------------------------------------------------------------------ budowa
    def _build(self) -> None:
        lay = QVBoxLayout(self)
        lay.addWidget(_muted(tr("To dodatek, bez niego program też działa. Rękopisy i słabe zdjęcia lepiej czyta asystent AI: Claude, ChatGPT, "
                             "Gemini albo inny, z którego korzystasz. Niczego nie trzeba łączyć: kopiujesz polecenie i gotowe obrazy "
                             "do swojego czatu, a odpowiedź wklejasz tutaj. Nagrania i nuty powstają na Twoim komputerze.")))
        split = QSplitter(Qt.Vertical)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        self.thumbs = QListWidget()
        self.thumbs.setViewMode(QListWidget.IconMode)
        self.thumbs.setIconSize(QSize(220, 160))
        self.thumbs.setResizeMode(QListWidget.Adjust)
        self.thumbs.setMovement(QListWidget.Static)
        self.thumbs.setFixedHeight(230)
        self.thumbs.itemDoubleClicked.connect(lambda it: os.startfile(it.data(Qt.UserRole)))  # noqa: S606
        tl.addWidget(self.thumbs)
        row = QHBoxLayout()
        self.img_info = _muted(tr("Przygotowanie obrazów…"))
        b_dir = QPushButton(tr("📂 Otwórz folder z obrazami"))
        b_dir.clicked.connect(lambda: self.images and os.startfile(str(self.images[0].path.parent)))  # noqa: S606
        row.addWidget(self.img_info, 1)
        row.addWidget(b_dir)
        tl.addLayout(row)
        split.addWidget(top)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._chat_tab(), tr("Przez Twój czat"))
        self.tabs.addTab(self._api_tab(), tr("Automatycznie: Claude, płatny klucz"))
        self.tabs.setCurrentIndex(1 if self.settings.get("hybrid_mode") == "api" else 0)
        split.addWidget(self.tabs)
        split.setSizes([280, 520])
        lay.addWidget(split, 1)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.RichText)
        lay.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.hide()
        lay.addWidget(self.progress)
        bottom = QHBoxLayout()
        self.cancel_btn = QPushButton(tr("Przerwij"))
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(self.runner.cancel)
        self.load_btn = QPushButton(tr("Wczytaj odczyt do programu  →"))
        self.load_btn.setObjectName("primary")
        self.load_btn.setEnabled(False)
        self.load_btn.clicked.connect(self._accept)
        close = QPushButton(tr("Zamknij"))
        close.clicked.connect(self.reject)
        bottom.addWidget(self.cancel_btn)
        bottom.addStretch(1)
        bottom.addWidget(close)
        bottom.addWidget(self.load_btn)
        lay.addLayout(bottom)

    def _chat_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        steps = QHBoxLayout()
        self.assistant = QComboBox()
        for k, (name, _url, _lim) in ASSISTANTS.items():
            self.assistant.addItem(tr(name) if k == "other" else name, k)
        self.assistant.setCurrentIndex(max(0, self.assistant.findData(self.settings.get("chat_assistant", "claude"))))
        self.assistant.setAccessibleName(tr("Asystent:"))
        self.assistant.currentIndexChanged.connect(self._assistant_changed)
        steps.addWidget(QLabel(tr("Asystent:")))
        steps.addWidget(self.assistant)
        self.copy_prompt_btn = QPushButton(tr("1. Kopiuj polecenie"))
        self.copy_prompt_btn.clicked.connect(self._copy_prompt)
        self.copy_imgs_btn = QPushButton(tr("2. Kopiuj obrazy"))
        self.copy_imgs_btn.setToolTip(tr("Wklej w okno czatu (Ctrl+V) albo przeciągnij pliki z folderu z obrazami"))
        self.copy_imgs_btn.clicked.connect(self._copy_images)
        self.open_btn = QPushButton(tr("Otwórz czat"))
        self.open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(ASSISTANTS[self.assistant.currentData()][1])))
        for b in (self.copy_prompt_btn, self.copy_imgs_btn, self.open_btn):
            b.setEnabled(b is self.open_btn and bool(ASSISTANTS[self.assistant.currentData()][1]))
            steps.addWidget(b)
        steps.addStretch(1)
        v.addLayout(steps)
        v.addWidget(_muted(tips_chat()))
        v.addWidget(QLabel(tr("3. Wklej tu całą odpowiedź asystenta (także tę z poprawkami):")))
        self.paste = QPlainTextEdit()
        self.paste.setPlaceholderText('```json\n{ "title": …, "measures": [ … ] }\n```')
        v.addWidget(self.paste, 1)
        row = QHBoxLayout()
        b_check = QPushButton(tr("Sprawdź odpowiedź"))
        b_check.setObjectName("primary")
        b_check.clicked.connect(self._check_pasted)
        self.copy_fix_btn = QPushButton(tr("Kopiuj prośbę o poprawki"))
        self.copy_fix_btn.setEnabled(False)
        self.copy_fix_btn.clicked.connect(lambda: self._to_clipboard(self._fix_prompt(), tr("Prośba o poprawki skopiowana. "
                                                                     "Wklej ją w tym samym czacie.")))
        row.addWidget(b_check)
        row.addWidget(self.copy_fix_btn)
        row.addStretch(1)
        v.addLayout(row)
        return w

    def _api_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        f = QFormLayout()
        self.model = QComboBox()
        for k, (label, _pin, _pout) in api_client.MODELS.items():
            self.model.addItem(tr(label), k)
        self.model.setCurrentIndex(max(0, self.model.findData(api_client.current_model(self.settings.get("claude_model")))))
        self.model.currentIndexChanged.connect(self._update_cost)
        self.key_lbl = QLabel("")
        key_row = QHBoxLayout()
        key_row.addWidget(self.key_lbl, 1)
        b_key = QPushButton(tr("Ustaw klucz…"))
        b_key.clicked.connect(self._set_key)
        key_row.addWidget(b_key)
        f.addRow(tr("Model:"), with_hint(self.model, model_hints()))
        f.addRow(tr("Klucz API:"), key_row)
        v.addLayout(f)
        self.cost_lbl = QLabel("")
        self.cost_lbl.setWordWrap(True)
        self.cost_lbl.setTextFormat(Qt.RichText)
        v.addWidget(self.cost_lbl)
        v.addWidget(_muted(tr("Klucz API jest płatny za użycie, osobno od konta claude.ai (console.anthropic.com). "
                           "Przechowywany w Menedżerze poświadczeń Windows. Program wysyła tylko obrazy nut i polecenie – "
                           "dopiero po Twoim potwierdzeniu. Błędy rytmu poprawia automatycznie (do "
                           f"{int(self.settings.get('claude_fix_rounds', 2))} rund).")))
        self.send_btn = QPushButton(tr("Wyślij do Claude"))
        self.send_btn.setObjectName("primary")
        self.send_btn.setEnabled(False)
        self.send_btn.clicked.connect(self._send_api)
        row = QHBoxLayout()
        row.addWidget(self.send_btn)
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        self._update_key()
        return w

    # ------------------------------------------------------------------ obrazy
    def _busy(self, on: bool, text: str = "") -> None:
        self.progress.setVisible(on)
        self.cancel_btn.setVisible(on)
        self.progress.setRange(0, 100)
        if text:
            self.status.setText(text)

    def _prog(self, p: int, t: str) -> None:
        if p < 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(p)
        if t:
            self.status.setText(tr(t))

    def _prepare(self) -> None:
        self._busy(True, tr("Przygotowanie obrazów…"))
        self.assistant.setEnabled(False)
        self.runner.start(Task(build_images, self.project, limits=ASSISTANTS[self.assistant.currentData()][2]),
                          self._prepared, self._failed, self._prog)

    def _assistant_changed(self) -> None:
        """Inny asystent = inny największy obraz: przygotuj obrazy jeszcze raz, jeśli limit się zmienił."""
        from ..core.paths import save_settings
        old = ASSISTANTS[self.settings.get("chat_assistant", "claude")][2]
        key = self.assistant.currentData()
        self.settings["chat_assistant"] = key
        save_settings(self.settings)
        self.open_btn.setEnabled(bool(ASSISTANTS[key][1]))
        if ASSISTANTS[key][2] != old and not self.runner.busy():
            self.copy_imgs_btn.setEnabled(False)
            self._prepare()

    def _prepared(self, images: list) -> None:
        self._busy(False, "")
        self.assistant.setEnabled(True)
        self.images = images
        self.thumbs.clear()
        for k, im in enumerate(images, 1):
            pm = QPixmap(str(im.path)).scaled(220, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            it = QListWidgetItem(QIcon(pm), f"{k}. {tr(im.label)}")
            it.setData(Qt.UserRole, str(im.path))
            self.thumbs.addItem(it)
        numbered = sum(1 for im in images if im.first_measure is not None)
        self.img_info.setText(tr(f"{len(images)} obrazów") + (tr(f" · numery taktów na {numbered} z nich") if numbered else
                              tr(" · bez numerów taktów (układ nie wykryty pewnie – asystent ponumeruje je sam)")) +
                              tr(" · podwójne kliknięcie = podgląd"))
        pages = len({im.page for im in images})
        self.prompt = build_prompt(self.project.title, self.project.voice, pages, images,
                                   self.settings.get("claude_prompt"))
        self.copy_prompt_btn.setEnabled(True)
        self.copy_imgs_btn.setEnabled(True)
        self._update_cost()
        self.status.setText(tr("Obrazy gotowe. Zacznij od „1. Kopiuj polecenie”."))

    def _failed(self, msg: str, detail: str) -> None:
        self._busy(False)
        if msg == "Anulowano.":
            self.status.setText(tr("Przerwano."))
            return
        self.status.setText(f"<span style='color:#e66'>✖ {tr(msg)}</span>")

    # ------------------------------------------------------------------ czat
    def _to_clipboard(self, text: str, msg: str) -> None:
        QApplication.clipboard().setText(text)
        self.status.setText(msg)

    def _copy_prompt(self) -> None:
        self._to_clipboard(self.prompt, tr("Polecenie skopiowane. Wklej je w nowym czacie, dołącz obrazy (krok 2) "
                                        "i wyślij jedną wiadomością."))

    def _copy_images(self) -> None:
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(str(im.path)) for im in self.images])
        QApplication.clipboard().setMimeData(md)
        self.status.setText(tr(f"Skopiowano {len(self.images)} plików obrazów – wklej je w okno czatu (Ctrl+V). Jeśli "
                            "przeglądarka ich nie przyjmie, przeciągnij pliki z folderu z obrazami."))

    def _fix_prompt(self) -> str:
        if self.work and self.work.get("_cut"):
            return continue_prompt(max((m["n"] for m in self.work["measures"] if isinstance(m["n"], int)), default=0))
        return correction_prompt(self.problems, self.project.title)

    def _save_answer(self, text: str, tag: str) -> None:
        try:
            d = self.project.work / "claude"
            d.mkdir(parents=True, exist_ok=True)
            (d / f"odpowiedz_{tag}_{datetime.now():%Y%m%d_%H%M%S}.txt").write_text(text, encoding="utf-8")
        except OSError:
            pass

    def _check_pasted(self) -> None:
        text = self.paste.toPlainText()
        try:
            data = extract_json(text)
            self._save_answer(text, "czat")
            cut = data.pop("_cut", False)
            more = bool(self.work and self.work.get("_cut")) and data.get("measures") and \
                normalize(data)["measures"][0]["n"] != self.work["measures"][0]["n"]        # dalszy ciąg urwanej odpowiedzi
            full = not more and (self.work is None or "title" in data or len(data.get("measures", [])) >= \
                0.8 * len(self.work["measures"]))
            if full:
                self.work = normalize(data)
                what = tr("Wczytano odczyt")
            else:
                done = merge_fix(self.work, data)
                what = tr(f"Wczytano poprawki taktów {', '.join(str(n) for n in done)}")
            self.work["_cut"] = cut
        except JSONImportError as exc:
            self.status.setText(f"<span style='color:#e66'>✖ {tr(str(exc))}</span>")
            return
        self.paste.clear()
        self._after_read(what)

    def _after_read(self, what: str) -> None:
        self.problems = [p for p in check(self.work) if p.hard]
        n = len(self.work["measures"])
        low = sum(1 for m in self.work["measures"] if m.get("confidence") in ("low", "medium"))
        if self.work.get("_cut"):
            self.status.setText(tr(f"<span style='color:#fc6'>Odpowiedź urwała się po takcie {self.work['measures'][-1]['n']}.</span> "
                                "Kliknij „Kopiuj prośbę o poprawki” i wklej ją w tym samym czacie, a dalszy ciąg wklej tutaj."))
        elif self.problems:
            lst = "<br>".join(tr(f"• takt {p.n}: {p.text}") if p.n is not None else f"• {tr(p.text)}" for p in self.problems[:12])
            more = tr(f"<br>… i {len(self.problems) - 12} więcej") if len(self.problems) > 12 else ""
            self.status.setText(tr(f"{what}: {n} taktów. <b>Błędy ({len(self.problems)}):</b><br>{lst}{more}<br>"
                                "Skopiuj prośbę o poprawki i wklej ją w tym samym czacie – albo wczytaj mimo to "
                                "(złe takty zostaną oznaczone do sprawdzenia)."))
        else:
            self.status.setText(tr(f"<span style='color:#5c5'>✔ {what}: {n} taktów, sumy rytmiczne poprawne.</span>")
                                + (tr(f" Asystent oznaczył {low} niepewnych taktów – będą zaznaczone do sprawdzenia.")
                                   if low else ""))
        self.copy_fix_btn.setEnabled(bool(self.problems or self.work.get("_cut")))
        self.load_btn.setEnabled(True)

    # ------------------------------------------------------------------ API
    def _update_key(self) -> None:
        k = api_client.get_key()
        self.key_lbl.setText(api_client.mask(k) if k else tr("brak – kliknij „Ustaw klucz…”"))
        self._update_cost()

    def _set_key(self) -> None:
        key, ok = QInputDialog.getText(self, tr("Klucz API Anthropic"), tr("Wklej klucz (sk-ant-…):"), QLineEdit.Password)
        if ok and key.strip():
            api_client.set_key(key)
            self._update_key()

    def _hint_measures(self) -> int | None:
        nums = [im.last_measure for im in self.images if im.last_measure]
        if nums:
            return max(nums)
        if self.omr_piece and self.omr_piece.get("measures"):
            return len(self.omr_piece["measures"])
        return None

    def _update_cost(self) -> None:
        if not hasattr(self, "send_btn"):
            return
        if not self.images:
            self.cost_lbl.setText("")
            return
        est = api_client.estimate(self.images, self.prompt, self.model.currentData(), self._hint_measures())
        self._est = est
        self.cost_lbl.setText(tr(f"Szacowany koszt: <b>{est.text()}</b> · obrazy do wysłania: {len(self.images)} "
                              f"(~{est.input_tokens // 1000} tys. tokenów)"))
        has_key = bool(api_client.get_key())
        self.send_btn.setEnabled(has_key and not self.runner.busy())
        self.send_btn.setText(tr(f"Wyślij do Claude (~{dec(f'{est.usd_mid:.2f}')} USD)"))

    def _send_api(self) -> None:
        est = self._est
        if QMessageBox.question(
                self, tr("Wysłać do Claude?"),
                tr(f"Do Anthropic zostanie wysłanych {len(self.images)} obrazów nut i polecenie "
                f"(model: {api_client.MODELS[est.model][0].split(' – ')[0]}).\n\nSzacowany koszt: {est.text()} – "
                "naliczany na Twoim koncie API.\n\nWysłać?")) != QMessageBox.Yes:
            return
        st = dict(self.settings)
        st["claude_model"] = self.model.currentData()
        self.send_btn.setEnabled(False)
        self._busy(True, tr("Wysyłanie do Claude…"))
        task = Task(api_client.read_with_claude, self.images, self.prompt, st, title=self.project.title)
        self.runner.start(task, self._api_done, self._api_failed, self._prog)

    def _api_done(self, res) -> None:
        self._busy(False)
        for t in res.texts:
            self._save_answer(t, "api")
        self.work = res.piece
        what = tr(f"Odczyt przez API ({res.rounds} {'runda' if res.rounds == 1 else 'rundy'}, "
                f"koszt {dec(f'{res.usd:.2f}')} USD)")
        self._after_read(what)
        self._update_cost()

    def _api_failed(self, msg: str, detail: str) -> None:
        self._failed(msg, detail)
        self._update_cost()

    # ------------------------------------------------------------------ koniec
    def _accept(self) -> None:
        if not self.work:
            return
        if self.problems and QMessageBox.question(
                self, tr("Wczytać mimo błędów?"), tr(f"{len(self.problems)} problemów nie poprawiono. Te takty zostaną "
                "oznaczone na czerwono do sprawdzenia w kroku 2. Wczytać?")) != QMessageBox.Yes:
            return
        self.work.pop("_cut", None)
        piece, _ = finalize(self.work, self.project.title, self.project.voice)
        self.result_piece = piece
        self.accept()

    def reject(self) -> None:
        if self.runner.busy():
            if QMessageBox.question(self, tr("Przerwać?"), tr("Trwa zadanie. Przerwać?")) != QMessageBox.Yes:
                return
            self.runner.cancel()
        super().reject()


# ---------------------------------------------------------------------- zakładka ustawień
def claude_settings_tab(settings: dict):
    w = QWidget()
    v = QVBoxLayout(w)
    f = QFormLayout()
    mode = QComboBox()
    mode.addItem(tr("przez Twój czat (kopiuj i wklej)"), "chat")
    mode.addItem(tr("automatycznie: Claude, płatny klucz"), "api")
    mode.setCurrentIndex(max(0, mode.findData(settings.get("hybrid_mode", "chat"))))
    model = QComboBox()
    for k, (label, _pin, _pout) in api_client.MODELS.items():
        model.addItem(tr(label), k)
    model.setCurrentIndex(max(0, model.findData(api_client.current_model(settings.get("claude_model")))))
    effort = QComboBox()
    for k, label in efforts().items():
        effort.addItem(label, k)
    effort.setCurrentIndex(max(0, effort.findData(settings.get("claude_effort", "high"))))
    rounds = QSpinBox()
    rounds.setRange(0, 4)
    rounds.setValue(int(settings.get("claude_fix_rounds", 2)))
    key_lbl = QLabel(api_client.mask(api_client.get_key()))
    key_edit = QLineEdit()
    key_edit.setEchoMode(QLineEdit.Password)
    key_edit.setPlaceholderText("sk-ant-…")
    b_save, b_del = QPushButton(tr("Zapisz klucz")), QPushButton(tr("Usuń klucz"))

    def save_key():
        if key_edit.text().strip():
            api_client.set_key(key_edit.text())
            key_edit.clear()
            key_lbl.setText(api_client.mask(api_client.get_key()))

    def del_key():
        api_client.delete_key()
        key_lbl.setText(api_client.mask(None))
    b_save.clicked.connect(save_key)
    b_del.clicked.connect(del_key)
    kr = QHBoxLayout()
    kr.addWidget(key_edit, 1)
    kr.addWidget(b_save)
    kr.addWidget(b_del)
    f.addRow(tr("Sposób:"), mode)
    f.addRow(tr("Model (płatny klucz):"), with_hint(model, model_hints()))
    f.addRow(tr("Staranność (płatny klucz):"), effort)
    f.addRow(tr("Rundy automatycznych poprawek:"), rounds)
    f.addRow(tr("Klucz API:"), key_lbl)
    f.addRow("", kr)
    v.addLayout(f)
    v.addWidget(_muted(tr("Klucz trafia do Menedżera poświadczeń Windows (nie do pliku ustawień). Klucz API jest płatny "
                       "za użycie, osobno od konta claude.ai – utworzysz go na console.anthropic.com.")))
    fields = QLabel(tr("Polecenie dla asystenta (pola: <TYTUŁ>, <N>, <GŁOS>, <OPIS>; opis formatu odpowiedzi jest dodawany "
                       "automatycznie):"))
    fields.setTextFormat(Qt.PlainText)          # „<TITLE>” po angielsku to dla Qt znacznik HTML i ucina resztę zdania
    fields.setWordWrap(True)
    v.addWidget(fields)
    prompt = QPlainTextEdit(settings.get("claude_prompt") or default_prompt())
    v.addWidget(prompt, 1)
    b_def = QPushButton(tr("Przywróć domyślne polecenie"))
    b_def.clicked.connect(lambda: prompt.setPlainText(default_prompt()))
    v.addWidget(b_def, 0, Qt.AlignLeft)

    def apply(s: dict) -> None:
        s["hybrid_mode"] = mode.currentData()
        s["claude_model"] = model.currentData()
        s["claude_effort"] = effort.currentData()
        s["claude_fix_rounds"] = rounds.value()
        txt = prompt.toPlainText().strip()
        s["claude_prompt"] = "" if txt == default_prompt().strip() else txt
    return tr("Asystent AI"), w, apply
