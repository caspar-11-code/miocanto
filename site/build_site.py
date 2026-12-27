"""Buduje stronę do site/dist/ (angielska w katalogu głównym, polska w pl/). Bez zewnętrznych bibliotek i bez serwera,
index.html otwiera się też podwójnym kliknięciem. Strona mieszka pod SITE, w folderze miocanto/ strony głównej.

  .venv\\Scripts\\python.exe site\\build_site.py [--hub FOLDER_STRONY_GLOWNEJ]

Przycisk pobierania prowadzi do instalatora z wydania v<VERSION> na GitHubie (REPO), a rozmiar bierze z pliku w wydanie\\.
Najpierw wydanie, potem strona. Z --hub gotowa strona trafia też do FOLDER/miocanto (samo skopiowanie, bez publikacji). Materiały demo robi site/demo/make_demo.py, a obrazek do
udostępniania site/demo/og_image.py. Na stronie nie ma skryptów ani stylów w treści, bo strona główna ich nie dopuszcza.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from altextractor.appinfo import APP_NAME, VERSION  # noqa: E402
from texts import EN, PL  # noqa: E402

SRC, DEMO, DIST = HERE / "src", HERE / "demo" / "out", HERE / "dist"
SITE = "https://gamestheory.org/miocanto/"
REPO = "https://github.com/caspar-11-code/miocanto"
SETUP = f"{APP_NAME}-{VERSION}-setup.exe"
MAIL = ("k.holda", "silsense.pl")     # dokąd idą wiadomości z formularza (jak w innych produktach); adres składa dopiero skrypt strony
TOKEN = re.compile(r"\{\{(\w+)\}\}")


def svg(path: Path, crop: bool = False) -> str:
    """SVG z LilyPonda do wstawienia w stronę: bez rozmiaru w mm; crop obcina puste marginesy na dole i górze."""
    s = path.read_text(encoding="utf-8")
    s = re.sub(r"<style.*?</style>", "", s, flags=re.S)
    s = re.sub(r"(<svg[^>]*?) width=\"[^\"]*\" height=\"[^\"]*\"", r"\1", s, count=1)
    if crop:
        ys = [float(y) for y in re.findall(r"translate\([-\d.]+, ([-\d.]+)\)", s)]
        w = float(re.search(r'viewBox="[-\d.]+ [-\d.]+ ([\d.]+)', s)[1])
        y0, y1 = min(ys) - 4.5, max(ys) + 2.5
        s = re.sub(r'viewBox="[^"]*"', f'viewBox="0 {y0:.2f} {w:.2f} {y1 - y0:.2f}"', s, count=1)
    return re.sub(r">\s+<", "><", s).strip()


def soft(s: str) -> str:
    """Miękkie łączniki w dłuższych polskich słowach: akapity są wyjustowane, a przeglądarki nie umieją dzielić polskich słów.
    Dzieli między sylabami, po 3 litery z każdej strony: przed najdłuższą zbitką, od której może zaczynać się sylaba."""
    begin = re.compile(r"(?:ch|cz|dz|dź|dż|rz|sz|[bcćdfghjklłmnńprsśtwzźż]|[sś]?[pbtdkgfw](?:rz|r|l|ł)|ch(?:rz|r|l|ł)|s[tkpł]|ś[cpwl]|wt|ps|tw|[csz]j)$")
    names = {"telegramie", "noncommercial", "sibeliusa", "maszyński"}

    def word(m: re.Match) -> str:
        w = m[0]
        if w.lower() in names or not w[1:].islower():
            return w
        out, last = "", 0
        for k in re.finditer(r"(?<=[aąeęioóuy])[^aąeęioóuy]+(?=[aąeęioóuy])", w):
            cut = next(c for c in range(k.start(), k.end()) if begin.match(w[c:k.end()]))
            if 3 <= cut <= len(w) - 3:
                out, last = out + w[last:cut] + "\u00ad", cut
        return out + w[last:]
    return re.sub(r"(<[^>]*>)|(?<![\w{@./-])[^\W\d_]{8,}(?![\w}@./-])", lambda m: m[0] if m[1] else word(m), s)


def size(p: Path, lang: str) -> str:
    n = p.stat().st_size
    return f"{n / 1e6:.1f} MB".replace(".", "," if lang == "pl" else ".") if n > 9e5 else f"{max(1, round(n / 1e3))} KB"


def demo_js(lang: str, text: dict) -> tuple[str, dict, set[str]]:
    d = DEMO / lang
    demo = json.loads((d / "demo.json").read_text(encoding="utf-8"))
    read = json.loads((d / "reading.json").read_text(encoding="utf-8"))
    check = json.loads((d / "check.json").read_text(encoding="utf-8"))
    wrong = {v: x["wrong"] for v, x in read["voices"].items() if x["wrong"] or len(x["measures"]) != 12}
    slurs = sum(len(x["wrong_slurs"]) for x in read["voices"].values())
    if wrong or slurs != (2 if lang == "pl" else 0) or len(read["boxes"]) != 12:
        raise SystemExit(f"{lang}: odczyt demo różni się od opisu na stronie (nuty {wrong}, łuki {slurs}, "
                         f"ramki {len(read['boxes'])}) – popraw tekst p2_result w texts.py")
    W, H = read["page_size"]
    boxes = [[round(100 * x, 3) for x in (a / W, b / H, (c - a) / W, (e - b) / H)] for a, b, c, e in read["boxes"]]
    files = set(demo["sounds"].values()) | {"photo.jpg", "page.jpg", "assistant.jpg"} | {f"film_{v}.jpg" for v in "SATB"}
    for v in demo["voices"].values():
        files |= set(v["files"].values())
        v["sizes"] = {k: size(d / f, lang) for k, f in v["files"].items()}
    for v in check["voices"].values():
        for c in v.values():
            c["svg"] = svg(d / c["svg"], crop=True)
    data = {"media": f"demo/{lang}/" if lang == "en" else f"../demo/{lang}/", "text": text["js"], "score": svg(d / "score.svg"),
            "parts": {v: svg(d / f"part_{v}.svg") for v in "SATB"}, "check": check, "boxes": boxes, "ratio": W / H,
            "voices": demo["voices"], "sounds": demo["sounds"]}
    facts = {"seconds": str(round(read["seconds"])), "photo_h": str(jpeg_size(d / "photo.jpg")[1]), "page_h": str(jpeg_size(d / "page.jpg")[1]),
             "ai_h_px": str(jpeg_size(d / "assistant.jpg")[1]),
             "ai_command": html.escape("\n".join((d / "assistant.txt").read_text(encoding="utf-8").splitlines()[:4]))}
    return "window.DEMO = " + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + ";\n", facts, files


def jpeg_size(p: Path) -> tuple[int, int]:
    """Szerokość i wysokość JPEG z nagłówka SOF (bez Pillow: stronę buduje też serwer GitHuba)."""
    b, i = p.read_bytes(), 2
    while not (0xC0 <= b[i + 1] <= 0xCF and b[i + 1] not in (0xC4, 0xC8, 0xCC)):
        i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")


def data_block(lang: str, description: str) -> str:
    """Opis programu dla wyszukiwarek i asystentów AI (JSON-LD). Tylko to, co widać też na stronie."""
    setup = f"{REPO}/releases/download/v{VERSION}/{SETUP}"
    data = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": APP_NAME, "url": SITE + ("pl/" if lang == "pl" else ""),
            "description": description.replace("\u00ad", "").replace("\u00a0", " "), "applicationCategory": "MultimediaApplication",
            "operatingSystem": "Windows 10, Windows 11", "softwareVersion": VERSION.replace("-", " "), "downloadUrl": setup, "inLanguage": ["en", "pl"],
            "license": "https://polyformproject.org/licenses/noncommercial/1.0.0", "sameAs": REPO, "screenshot": f"{SITE}demo/{lang}/window.jpg",
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "PLN", "category": "Free for noncommercial use"},
            "publisher": {"@type": "Organization", "name": "Games Theory", "url": "https://gamestheory.org/"}}
    return '<script type="application/ld+json">\n' + json.dumps(data, ensure_ascii=False, indent=1).replace("<", "\\u003c") + "\n</script>"


def build(lang: str, text: dict) -> None:
    js, facts, files = demo_js(lang, text)
    out = DIST / "demo" / lang
    out.mkdir(parents=True, exist_ok=True)
    (out / "demo.js").write_text(js, encoding="utf-8", newline="\n")
    for f in sorted(files):
        shutil.copyfile(DEMO / lang / f, out / f)
    e = html.escape
    if lang == "pl":                       # te same akapity, które style.css justuje
        text = {k: [(a, soft(b)) for a, b in v] if k in ("limits", "phone_list", "ai_steps")
                else soft(v) if k in ("lead", "demo_p", "phone_p", "ai_p", "priv_p", "contact_p") else v for k, v in text.items()}
        nb = re.compile(r"(?<=[\s(„])([aiouwzAIOUWZ]) (?=\S)")                    # „i”, „w”, „z” nie zostają na końcu wiersza
        text = {k: nb.sub("\\1\u00a0", v) if isinstance(v, str) else
                [(nb.sub("\\1\u00a0", a), nb.sub("\\1\u00a0", b)) for a, b in v] if k in ("limits", "phone_list", "ai_steps", "get_steps", "spec")
                else v for k, v in text.items()}
    values = {k: v for k, v in text.items() if isinstance(v, str)}
    shot = HERE.parent / "docs/img" / f"window_{lang}.jpg"                # prawdziwe okno programu, to samo co w README
    shutil.copyfile(shot, out / "window.jpg")
    w, h = jpeg_size(shot)
    values.update(facts, window_w=str(w), window_h=str(h), lang=lang, app=e(APP_NAME), other="pl" if lang == "en" else "en",
                  other_href="pl/" if lang == "en" else "../", other_name="Polski" if lang == "en" else "English",
                  root="" if lang == "en" else "../", media=f"demo/{lang}/" if lang == "en" else f"../demo/{lang}/",
                  features="\n    ".join(f"<article><h3>{e(h)}</h3><ul>" + "".join(f"<li><b>{e(a)}</b>{e(b)}</li>" for a, b in items)
                                         + "</ul></article>" for h, items in text["features"]),
                  limits="".join(f"<article><h3>{e(a)}</h3><p>{e(b)}</p></article>" for a, b in text["limits"]),
                  spec="".join(f"<div><dt>{e(a)}</dt><dd>{b}</dd></div>" for a, b in text["spec"]),
                  phone_list="".join(f"<li><b>{e(a)}</b>{e(b)}</li>" for a, b in text["phone_list"]),
                  ai_steps="".join(f"<li><b>{e(a)}</b>{e(b)}</li>" for a, b in text["ai_steps"]),
                  c_topics="".join(f"<option>{e(a)}</option>" for a in text["c_topics"]),
                  url=SITE + ("pl/" if lang == "pl" else ""), url_en=SITE, url_pl=SITE + "pl/", mail_user=MAIL[0], mail_host=MAIL[1],
                  locale="pl_PL" if lang == "pl" else "en_US", locale_other="en_US" if lang == "pl" else "pl_PL",
                  og=f"{SITE}og-{lang}.png", data=data_block(lang, html.unescape(text["meta"])),
                  get_steps="".join(f"<li><b>{e(a)}</b>{e(b)}</li>" for a, b in text["get_steps"]),
                  repo=REPO, setup=f"{REPO}/releases/download/v{VERSION}/{SETUP}", version=VERSION.replace("-", " "),
                  setup_size=f"{round((HERE.parent / 'wydanie' / SETUP).stat().st_size / 1e6)} MB")
    page = (SRC / "page.html").read_text(encoding="utf-8")
    page = TOKEN.sub(lambda m: values[m[1]].replace("{app}", APP_NAME), page)
    dst = DIST / ("index.html" if lang == "en" else "pl/index.html")
    dst.parent.mkdir(exist_ok=True)
    dst.write_text(page, encoding="utf-8", newline="\n")


def clear(folder: Path) -> None:
    """Usuwa pliki, a foldery zostawia: OneDrive nie pozwala kasować folderów."""
    for f in folder.rglob("*"):
        if f.is_file():
            f.unlink()


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--hub", type=Path)
    a = a.parse_args()
    if a.hub and not (a.hub / "hub.js").is_file():
        raise SystemExit(f"To nie jest folder strony głównej: {a.hub}")
    if set(EN) != set(PL) or set(EN["js"]) != set(PL["js"]):
        raise SystemExit(f"Różne klucze tekstów: {set(EN) ^ set(PL) | set(EN['js']) ^ set(PL['js'])}")
    clear(DIST)
    DIST.mkdir(exist_ok=True)
    for lang, text in (("en", EN), ("pl", PL)):
        build(lang, text)
    for f in ("style.css", "app.js"):
        shutil.copyfile(SRC / f, DIST / f)
    shutil.copyfile(HERE.parent / "altextractor/app/theme/icon.png", DIST / "icon.png")
    for lang in ("en", "pl"):
        shutil.copyfile(HERE / "demo" / "out" / lang / "og.png", DIST / f"og-{lang}.png")
    (DIST / ".nojekyll").write_text("")
    n = [f for f in DIST.rglob("*") if f.is_file()]
    print(f"site/dist: {len(n)} plików, {sum(f.stat().st_size for f in n) / 1e6:.1f} MB")
    if a.hub:
        clear(a.hub / "miocanto")
        shutil.copytree(DIST, a.hub / "miocanto", ignore=shutil.ignore_patterns(".nojekyll"), dirs_exist_ok=True)
        print("skopiowane do", a.hub / "miocanto")


if __name__ == "__main__":
    main()
