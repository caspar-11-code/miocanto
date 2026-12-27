"""Zdjęcie okna programu do README i na stronę: docs/img/window_<język>.jpg (prawdziwy odczyt przykładowej kolędy).

  .venv\\Scripts\\python.exe site\\demo\\window_shot.py pl|en
"""
import os
import sys
import tempfile
import time
from pathlib import Path

lang = sys.argv[1]
ROOT = Path(__file__).resolve().parents[2]
os.environ.update(ALTEXTRACTOR_LANG=lang, ALTEXTRACTOR_USERDIR=tempfile.mkdtemp(prefix="miocanto_okno_"))
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from altextractor.app import theme  # noqa: E402
from altextractor.app.main_window import MainWindow  # noqa: E402

app = QApplication([])
theme.apply_theme(app, "light")
win = MainWindow()
win.setAttribute(Qt.WA_DontShowOnScreen)
win.resize(1360, 850)
win.show()
win.add_example()
win.start_import()
t = time.time()
while win.runner.busy() and time.time() - t < 90:
    app.processEvents()
    time.sleep(.02)
if not win.piece:
    raise SystemExit("Program nie odczytał przykładu.")
win.score.select(5, 0)
for _ in range(40):
    app.processEvents()
    time.sleep(.01)
out = ROOT / "docs" / "img" / f"window_{lang}.jpg"
out.parent.mkdir(exist_ok=True)
win.grab().toImage().save(str(out), "JPG", 88)
print(out, len(win.piece["measures"]), "taktów,", out.stat().st_size // 1000, "KB")
win.player.shutdown()
sys.stdout.flush()
os._exit(0)
