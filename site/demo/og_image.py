"""Obrazek do udostępniania linku (1200x630): site/demo/out/<język>/og.png. Potrzebny Edge albo Chrome.

  .venv\\Scripts\\python.exe site\\demo\\og_image.py
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from texts import EN, PL  # noqa: E402

BROWSERS = (shutil.which("msedge"), shutil.which("chrome"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe")
CSS = """body{margin:0;width:1200px;height:630px;overflow:hidden;background:#4d0d2c;color:#ffe4e1;font-family:"Palatino Linotype",Georgia,serif}
.l{display:flex;align-items:center;gap:16px;margin:58px 0 0 70px;font-size:44px;font-weight:700}.l svg{width:76px;fill:#ffb454}
h1{margin:26px 0 0 70px;font-size:82px;line-height:1.05;letter-spacing:-.015em}
.s{margin:46px 0 0 24px;width:1130px;height:400px;overflow:hidden;color:#b8788d}.s svg{display:block;width:100%;margin-top:-62px}.s .n{color:#96566f}.s .vA{color:#ffb454}"""
LOGO = '<svg viewBox="0 0 46 46"><path d="M5 33a18 18 0 0 1 36 0h-5a13 15 0 0 0-26 0z"/><circle cx="23" cy="32" r="4.6"/></svg>'


def main() -> None:
    browser = next((b for b in BROWSERS if b and Path(b).exists()), None)
    if not browser:
        raise SystemExit("Nie ma Edge ani Chrome")
    for lang, text in (("en", EN), ("pl", PL)):
        d = HERE / "out" / lang
        score = re.sub(r"<style.*?</style>", "", (d / "score.svg").read_text(encoding="utf-8"), flags=re.S)
        score = re.sub(r"(<svg[^>]*?) width=\"[^\"]*\" height=\"[^\"]*\"", r"\1", score, count=1)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            page, shot = Path(tmp) / "og.html", Path(tmp) / "og.png"
            page.write_text(f'<!DOCTYPE html><meta charset="utf-8"><style>{CSS}</style><div class="l">{LOGO}MioCanto</div>'
                            f'<h1>{text["h1"]}</h1><div class="s">{score[score.index("<svg"):]}</div>', encoding="utf-8")
            subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={Path(tmp) / 'p'}",
                            "--window-size=1200,630", f"--screenshot={shot}", page.as_uri()], check=True, capture_output=True, timeout=60)
            shutil.copyfile(shot, d / "og.png")
        print(lang, (d / "og.png").stat().st_size // 1000, "KB")


if __name__ == "__main__":
    main()
