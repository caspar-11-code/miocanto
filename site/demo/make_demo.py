"""Materiały do demo na stronę: „Cicha noc” (melodia F. X. Gruber 1818, słowa: J. F. Young 1859 i P. Maszyński, zm. 1934 –
domena publiczna; opracowanie na chór własne), odczytana PRAWDZIWYM programem z obrazu udającego zdjęcie z telefonu.
Wynik: site/demo/out/<język>/ (score.svg, photo.jpg, page.jpg, reading.json, part_<głos>.svg, demo.json, nagrania).

  .venv\\Scripts\\python.exe site\\demo\\make_demo.py                  wszystko, oba języki
  .venv\\Scripts\\python.exe site\\demo\\make_demo.py <etap> <język>   etap: score | read | check | sounds | films | helper
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = HERE / "out"
WORK = ROOT / "tools" / "_cache" / "demo"          # projekty robocze programu, poza stroną
LANGS = ("en", "pl")

# Jedna sylaba na nutę, łuk = kilka nut na sylabę. Polski tekst wymaga miejscami innego podziału rytmicznego.
VOICES = {
    "en": {
        "S": "f'8.( g'16) f'8 d'4. | f'8.( g'16) f'8 d'4. | c''4 c''8 a'4. | bes'4 bes'8 f'4. | "
             "g'4 g'8 bes'8.( a'16) g'8 | f'8. g'16 f'8 d'4. | g'4 g'8 bes'8. a'16 g'8 | f'8. g'16 f'8 d'4. | "
             "c''4 c''8 es''8. c''16 a'8 | bes'4.( d''4.) | bes'8.( f'16) d'8 f'8. es'16 c'8 | bes2.",
        "A": "d'8.( es'16) d'8 bes4. | d'8.( es'16) d'8 bes4. | es'4 es'8 es'4. | d'4 d'8 d'4. | "
             "es'4 es'8 g'8.( f'16) es'8 | d'8. es'16 d'8 bes4. | es'4 es'8 g'8. f'16 es'8 | d'8. es'16 d'8 bes4. | "
             "es'4 es'8 a'8. es'16 es'8 | d'4.( f'4.) | d'4 bes8 d'8. c'16 a8 | bes2.",
        "T": "bes4 bes8 f4. | bes4 bes8 f4. | a4 a8 c'4. | bes4 bes8 bes4. | bes4 bes8 bes4 bes8 | bes8. bes16 bes8 f4. | "
             "bes4 bes8 bes8. bes16 bes8 | bes8. bes16 bes8 f4. | a4 a8 c'8. a16 c'8 | f4.( bes4.) | "
             "f8.( bes16) f8 bes8. a16 es8 | d2.",
        "B": "bes,4 bes,8 bes,4. | bes,4 bes,8 bes,4. | f4 f8 f4. | bes,4 bes,8 bes,4. | es4 es8 es4 es8 | "
             "bes,8. bes,16 bes,8 bes,4. | es4 es8 es8. es16 es8 | bes,8. bes,16 bes,8 bes,4. | f4 f8 f8. f16 f8 | "
             "bes,4.( d4.) | d4 bes,8 f,8. f,16 f,8 | bes,2.",
    },
    "pl": {
        "S": "f'8.( g'16) f'8 d'4. | f'8.( g'16) f'8 d'4. | c''4 c''8 a'4 a'8 | bes'4 bes'8 f'4. | "
             "g'4 g'8 bes'8.( a'16) g'8 | f'8.( g'16) f'8 d'4 d'8 | g'4 g'8 bes'8.( a'16) g'8 | f'8.( g'16) f'8 d'4 d'8 | "
             "c''4 c''8 es''8.( c''16) a'8 | bes'4.( d''4.) | bes'8.( f'16) d'8 f'8.( es'16) c'8 | bes2.",
        "A": "d'8.( es'16) d'8 bes4. | d'8.( es'16) d'8 bes4. | es'4 es'8 es'4 es'8 | d'4 d'8 d'4. | "
             "es'4 es'8 g'8.( f'16) es'8 | d'8.( es'16) d'8 bes4 bes8 | es'4 es'8 g'8.( f'16) es'8 | "
             "d'8.( es'16) d'8 bes4 bes8 | es'4 es'8 a'8.( es'16) es'8 | d'4.( f'4.) | d'4 bes8 d'8.( c'16) a8 | bes2.",
        "T": "bes4 bes8 f4. | bes4 bes8 f4. | a4 a8 c'4 c'8 | bes4 bes8 bes4. | bes4 bes8 bes4 bes8 | bes4 bes8 f4 f8 | "
             "bes4 bes8 bes4 bes8 | bes4 bes8 f4 f8 | a4 a8 c'8.( a16) c'8 | f4.( bes4.) | "
             "f8.( bes16) f8 bes8.( a16) es8 | d2.",
        "B": "bes,4 bes,8 bes,4. | bes,4 bes,8 bes,4. | f4 f8 f4 f8 | bes,4 bes,8 bes,4. | es4 es8 es4 es8 | "
             "bes,4 bes,8 bes,4 bes,8 | es4 es8 es4 es8 | bes,4 bes,8 bes,4 bes,8 | f4 f8 f4 f8 | bes,4.( d4.) | "
             "d4 bes,8 f,4 f,8 | bes,2.",
    },
}
TITLE = {"en": "Silent Night", "pl": "Cicha noc"}
WORDS = {
    "en": "Si -- lent night, ho -- ly night, all is calm, all is bright, round yon vir -- gin mo -- ther and child, "
          "ho -- ly in -- fant so ten -- der and mild, sleep in hea -- ven -- ly peace, sleep in hea -- ven -- ly peace.",
    "pl": "Ci -- cha noc, świę -- ta noc, po -- kój nie -- sie lu -- dziom wszem, a u żłób -- ka Mat -- ka Świę -- ta "
          "czu -- wa sa -- ma u -- śmiech -- nię -- ta nad dzie -- ciąt -- ka snem, nad dzie -- ciąt -- ka snem.",
}
CREDIT = {"en": "Melody: F. X. Gruber (1818)", "pl": "Melodia: F. X. Gruber (1818)"}
STAVES = {"en": (("Soprano", "Alto"), ("Tenor", "Bass")), "pl": (("Sopran", "Alt"), ("Tenor", "Bas"))}
SOUNDS = ("upright", "piano", "organ", "flute", "violin", "choir", "oohs")
BPM = 69                                             # ćwierćnuta; ćwierćnuta z kropką = 46

# każda nuta w SVG dostaje klasę głosu i czas (w ćwierćnutach) – strona podświetla głos i nutę graną w nagraniu
TAG = """#(define ((tag cls) grob)
   (list (cons 'class cls)
         (cons 'data-t (number->string (exact->inexact (* 4 (ly:moment-main (grob::when grob))))))))
"""
GROBS = ("NoteHead", "Stem", "Flag", "Dots", "Beam", "Slur")


SUBTITLE = {"en": dict(S="Soprano, full tempo", A="Alto, full tempo", T="Tenor, full tempo", B="Bass, full tempo"),
            "pl": dict(S="Sopran, w tempie", A="Alt, w tempie", T="Tenor, w tempie", B="Bas, w tempie")}


def tags(cls: str) -> str:
    return " ".join(f'\\override {g}.output-attributes = #(tag "{cls}")' for g in GROBS)


def score_ly(lang: str) -> str:
    def voice(v: str, stem: str) -> str:
        return (f'\\new Voice = "{v}" {{ \\voice{stem} {tags("n v" + v)} \\key bes \\major \\time 6/8 '
                f'{VOICES[lang][v]} \\bar "|." }}')

    def staff(names) -> str:
        return "\\with { instrumentName = \\markup \\right-column { %s } }" % " ".join(f'"{x}"' for x in names)
    up, down = STAVES[lang]
    return f"""\\version "2.26.0"
{TAG}
#(set-global-staff-size 19)
\\paper {{ #(set-paper-size '(cons (* 210 mm) (* 190 mm))) top-margin = 9\\mm bottom-margin = 6\\mm
  left-margin = 13\\mm right-margin = 13\\mm indent = 17\\mm tagline = ##f ragged-last-bottom = ##f system-count = 3
  system-system-spacing.padding = #5 }}
\\header {{ title = "{TITLE[lang]}" composer = "{CREDIT[lang]}" }}
\\score {{
  \\new ChoirStaff <<
    \\new Staff {staff(up)} << \\clef treble \\tempo "Andante" 4. = 46 {voice("S", "One")} {voice("A", "Two")} >>
    \\new Lyrics \\lyricsto "S" {{ {WORDS[lang]} }}
    \\new Staff {staff(down)} << \\clef bass {voice("T", "One")} {voice("B", "Two")} >>
  >>
  \\layout {{ \\context {{ \\Score \\override SpacingSpanner.common-shortest-duration = #(ly:make-moment 1/8) }} }}
}}
"""


def lilypond(*args: str, cwd: Path, strict: bool = True) -> None:
    from altextractor.core.paths import tool
    p = subprocess.run([str(tool("lilypond")), "--loglevel=WARNING", *args], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode or strict and ("barcheck" in p.stderr.lower() or "error" in p.stderr.lower()):
        raise SystemExit("LilyPond:\n" + p.stderr[-3000:])


def photo(src: Path, dst: Path) -> None:
    """Obraz jak z telefonu: kartka na stole, lekka perspektywa, nierówne światło, szum. Na nim czyta silnik."""
    import cv2
    import numpy as np
    img = cv2.imdecode(np.fromfile(str(src), np.uint8), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    m = 90
    W, H = w + 2 * m, h + 2 * m
    quad = np.float32([[m + 26, m + 10], [m + w - 8, m + 34], [m + w - 30, m + h - 6], [m + 4, m + h - 28]])
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), quad)
    rng = np.random.default_rng(7)
    grain = rng.normal(0, 9, (H, W // 60 + 1)).astype(np.float32)
    wood = cv2.resize(cv2.GaussianBlur(grain, (0, 0), 1.2), (W, H), interpolation=cv2.INTER_CUBIC)[..., None]
    wood = wood + np.float32([58, 84, 116])
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), M, (W, H))
    shadow = cv2.GaussianBlur(np.roll(mask, (22, 16), (0, 1)), (0, 0), 18).astype(np.float32)[..., None] / 255
    a = mask.astype(np.float32)[..., None] / 255
    out = wood * (1 - 0.55 * shadow) * (1 - a) + cv2.warpPerspective(img, M, (W, H)).astype(np.float32) * a
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    light = 1.02 - 0.20 * (xx / W) - 0.10 * (yy / H)
    out = out * light[..., None] * np.float32([0.93, 0.98, 1.0]) + rng.normal(0, 4, out.shape)
    _, buf = cv2.imencode(".jpg", cv2.GaussianBlur(np.clip(out, 0, 255).astype(np.uint8), (3, 3), 0),
                          [cv2.IMWRITE_JPEG_QUALITY, 90])
    buf.tofile(str(dst))


def make_score(lang: str) -> None:
    d, w = OUT / lang, WORK / lang
    d.mkdir(parents=True, exist_ok=True)
    w.mkdir(parents=True, exist_ok=True)
    (w / "score.ly").write_text(score_ly(lang), encoding="utf-8")
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(lilypond, "--svg", "-dno-point-and-click", "-o", "score", "score.ly", cwd=w),
                pool.submit(lilypond, "--png", "-dresolution=300", "-o", "page", "score.ly", cwd=w)]
        [j.result() for j in jobs]
    shutil.copyfile(w / "score.svg", d / "score.svg")
    photo(w / "page.png", w / "photo.jpg")


# ------------------------------------------------------------------ odczyt programem i porównanie z oryginałem
def notes_of(tokens: list[str]) -> list[tuple]:
    from altextractor.core.model import parse_token
    evs = [parse_token(t) for t in tokens]
    return [(tuple(e.midis), float(e.dur), e.slur_start, e.slur_end) for e in evs]


def read(lang: str) -> None:
    from PIL import Image
    from altextractor.app.widgets.compare_view import measure_boxes
    from altextractor.core.importer import import_project
    from altextractor.core.model import ev_to_token, iter_measures
    from altextractor.core.paths import default_settings
    from altextractor.core.project import create_project
    settings = {**default_settings(), "omr_engine": "homr"}
    result: dict = {"voices": {}}
    folder = WORK / lang / "projekt"
    shutil.rmtree(folder, ignore_errors=True)
    proj = create_project(TITLE[lang], "S", [WORK / lang / "photo.jpg"], settings, folder)
    seconds = None
    for k, v in enumerate("SATB"):
        proj.voice = v
        res = import_project(proj, settings, engine="homr", reuse=k > 0)
        seconds = seconds or proj.pages[0]["seconds"]
        got = [[ev_to_token(e) for e in c.events] for c in iter_measures(res.piece)]
        want = [notes_of(m.split()) for m in VOICES[lang][v].split("|")]
        have = [notes_of(m) for m in got]
        n = max(len(have), len(want))
        have += [[]] * (n - len(have))
        bad = [i + 1 for i in range(n) if i >= len(want) or [x[:2] for x in have[i]] != [x[:2] for x in want[i]]]
        slur = [i + 1 for i in range(n) if i < len(want) and i + 1 not in bad and have[i] != want[i]]
        flags = {i + 1: m["flags"] for i, m in enumerate(res.piece["measures"]) if m.get("flags")}
        result["voices"][v] = {"measures": got, "wrong": bad, "wrong_slurs": slur, "flags": flags,
                               "warnings": res.warnings}
        print(lang, v, "takty", len(got), "| złe nuty:", bad, "| złe łuki:", slur, "| oznaczone:", flags, "|",
              res.warnings)
    page = proj.work / proj.pages[0]["image"]
    result.update(boxes=measure_boxes(page), seconds=seconds)
    with Image.open(page) as im:
        result["page_size"] = im.size
        im.convert("RGB").resize((1400, round(1400 * im.height / im.width))).save(OUT / lang / "page.jpg", quality=80)
    with Image.open(WORK / lang / "photo.jpg") as im:
        im.resize((1400, round(1400 * im.height / im.width))).save(OUT / lang / "photo.jpg", quality=80)
    (OUT / lang / "reading.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(lang, "ramki", len(result["boxes"]), "strona", result["page_size"], "czas", seconds)


# ------------------------------------------------------------------ nagrania i nuty jednego głosu
def true_piece(lang: str, voice: str, measures: int = 99) -> dict:
    """Utwór taki jak w partyturze (odczyt po poprawkach), w formacie programu."""
    words = WORDS[lang].replace(" -- ", "- ").split()
    ms, in_slur = [], False
    for n, m in enumerate(VOICES[lang][voice].split("|"), 1):
        evs = []
        for t in m.split():
            evs.append({"lily": t} if in_slur else {"lily": t, "syl": words.pop(0)})
            in_slur = "(" in t or (in_slur and ")" not in t)
        ms.append({"n": n, "events": evs})
    if words:
        raise SystemExit(f"{lang} {voice}: tekst nie pasuje do nut, zostało {words}")
    ms[0].update(time="6/8", key="bes major", tempo={"text": "Andante", "bpm": BPM})
    return {"title": TITLE[lang], "composer": CREDIT[lang], "voice": voice, "pages": 1, "form": {},
            "clef": "bass" if voice in "TB" else "treble", "measures": ms[:measures]}


def part_svg(name: str, piece: dict, settings: dict, dst: Path, size=(150, 118), strict: bool = True) -> None:
    """Nuty jednego głosu z prawdziwego programu, złamane pod wąski ekran, z czasem przy każdej nucie."""
    from altextractor.render.lilypond_writer import piece_to_ly
    ly = piece_to_ly(piece, settings)
    ly = re.sub(r'(\\version "[^"]+")', lambda m: m[1] + "\n" + TAG, ly, count=1)
    ly = ly.replace('#(set-paper-size "a4")', f"#(set-paper-size '(cons (* {size[0]} mm) (* {size[1]} mm)))")
    ly = ly.replace("15\\mm", "6\\mm").replace("12\\mm", "5\\mm")
    ly = ly.replace("\\dynamicUp", "\\dynamicUp " + tags("n"), 1)
    w = WORK / "svg" / name
    w.mkdir(parents=True, exist_ok=True)
    (w / "part.ly").write_text(ly, encoding="utf-8")
    lilypond("--svg", "-dno-point-and-click", "-o", "part", "part.ly", cwd=w, strict=strict)
    shutil.copyfile(w / "part.svg", dst)


def check(lang: str) -> None:
    """Krok „Sprawdź”: takt 9 z CELOWO zepsutą pierwszą nutą (ćwierćnuta odczytana jako ósemka), prawdziwy komunikat
    programu i trzy wartości do wyboru. Na stronie jest napisane, że błąd wprowadziliśmy sami."""
    from altextractor.core.i18n import tr
    from altextractor.core.paths import default_settings
    from altextractor.core.validate import validate_piece
    settings = {**default_settings(), "bar_numbers": "none"}
    out: dict = {"measure": 9, "voices": {}}

    def job(v: str, dur: str) -> None:
        piece = true_piece(lang, v)
        m = piece["measures"][8]
        first = m["events"][0]
        assert first["lily"].endswith("4"), first
        first["lily"] = first["lily"][:-1] + dur
        validate_piece(piece, v)
        one = {**piece, "title": "", "composer": "", "measures": [{**m, "time": "6/8", "key": "bes major"}]}
        name = f"check_{v}_{ {'8': 'short', '4': 'ok', '4.': 'long'}[dur] }.svg"
        part_svg(f"{lang}_{name}", one, settings, OUT / lang / name, (92, 30), strict=False)
        out["voices"].setdefault(v, {})[dur] = {"svg": name, "flags": [tr(f) for f in m.get("flags") or []]}
    with ThreadPoolExecutor(4) as pool:
        [j.result() for j in [pool.submit(job, v, d) for v in "SATB" for d in ("8", "4", "4.")]]
    (OUT / lang / "check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print(lang, out["voices"]["A"])


def sounds(lang: str) -> None:
    from altextractor.core.model import load_piece, save_piece
    from altextractor.core.paths import default_settings
    from altextractor.core.performance import build_performance
    from altextractor.render.audio import media_duration
    from altextractor.render.generate import generate_outputs
    settings = {**default_settings(), "soundfont": "MuseScore_General.sf3", "mp3_bitrate": "96k", "phone_film": False}
    d = OUT / lang
    demo: dict = {"title": TITLE[lang], "voices": {}, "sounds": {}}

    def voice_job(v: str) -> None:
        part_svg(f"{lang}_{v}", true_piece(lang, v), settings, d / f"part_{v}.svg")
        w = WORK / lang / f"wynik_{v}"
        shutil.rmtree(w, ignore_errors=True)
        piece = true_piece(lang, v)
        save_piece(piece, WORK / lang / f"{v}.json")
        rep = generate_outputs(load_piece(WORK / lang / f"{v}.json"), w, settings)
        if not rep["ok"] or rep["warnings"]:
            raise SystemExit(f"{lang} {v}: {rep['warnings']} {rep['checks']}")
        files = {}
        for k, p in rep["files"].items():
            shutil.copyfile(p, d / Path(p).name)
            files[k] = Path(p).name
        plain = build_performance(piece, settings, 1.0)
        zero = plain.seconds_at(plain.count_in_beats)
        demo["voices"][v] = {"files": files, "start": round(zero, 3), "sec_per_quarter": round(60 / BPM, 5),
                             "slow": settings["slow_factor"],
                             "seconds": {k: round(media_duration(d / files[k]), 2) for k in ("tempo", "wolno")}}

    def sound_job(s: str) -> None:
        w = WORK / lang / f"brzmienie_{s}"
        shutil.rmtree(w, ignore_errors=True)
        rep = generate_outputs(true_piece(lang, "A", 4), w, {**settings, "voice_sound": s, "count_in": False,
                                                             "cues": False}, musicxml=False)
        shutil.copyfile(rep["files"]["tempo"], d / f"sound_{s}.mp3")
        demo["sounds"][s] = f"sound_{s}.mp3"
    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(voice_job, v) for v in "SATB"] + [pool.submit(sound_job, s) for s in SOUNDS]
        [j.result() for j in jobs]
    (d / "demo.json").write_text(json.dumps(demo, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    mb = sum(f.stat().st_size for f in d.iterdir()) / 1e6
    print(lang, "pliki:", len(list(d.iterdir())), f"{mb:.1f} MB")


def films(lang: str) -> None:
    """Film na telefon (w tempie) dla każdego głosu, z gotowych nagrań z etapu sounds, i obrazek startowy filmu."""
    from altextractor.core.model import file_word, load_piece, output_basename
    from altextractor.core.paths import default_settings, tool
    from altextractor.render.film import make_film
    d = OUT / lang
    demo = json.loads((d / "demo.json").read_text(encoding="utf-8"))
    for v in "SATB":
        piece = load_piece(WORK / lang / f"{v}.json")
        out = make_film(piece, d / demo["voices"][v]["files"]["tempo"], d / f"{output_basename(piece)}_{file_word('film')}.mp4",
                        default_settings(), 1.0, SUBTITLE[lang][v])
        demo["voices"][v]["files"]["film"] = out.name
        subprocess.run([str(tool("ffmpeg")), "-y", "-loglevel", "error", "-ss", "7", "-i", str(out), "-frames:v", "1", "-vf", "scale=540:-2",
                        "-q:v", "4", str(d / f"film_{v}.jpg")], check=True)
        print(lang, out.name, out.stat().st_size // 1000, "KB")
    (d / "demo.json").write_text(json.dumps(demo, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def helper(lang: str) -> None:
    """Prawdziwe polecenie i obraz, które program przygotowuje dla asystenta AI (część strony „Asystent AI”)."""
    from PIL import Image
    from altextractor.core.paths import default_settings
    from altextractor.core.project import create_project
    from altextractor.hybrid.overlay import build_images
    from altextractor.hybrid.prompt_builder import build_prompt
    folder = WORK / lang / "asystent"
    shutil.rmtree(folder, ignore_errors=True)
    proj = create_project(TITLE[lang], "A", [WORK / lang / "photo.jpg"], default_settings(), folder)
    images = build_images(proj)
    with Image.open(images[0].path) as im:
        im.convert("RGB").resize((1100, round(1100 * im.height / im.width)), Image.LANCZOS).save(OUT / lang / "assistant.jpg", quality=82)
    (OUT / lang / "assistant.txt").write_text(build_prompt(TITLE[lang], "A", 1, images), encoding="utf-8", newline="\n")
    print(lang, "obrazy dla asystenta:", len(images), images[0].label)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    if len(sys.argv) == 3:
        {"score": make_score, "read": read, "sounds": sounds, "check": check, "films": films, "helper": helper}[sys.argv[1]](sys.argv[2])
        sys.exit()
    for stage in ("score", "read", "check", "sounds", "films", "helper"):
        for lang in LANGS:
            subprocess.run([sys.executable, __file__, stage, lang], check=True, env={
                **os.environ, "ALTEXTRACTOR_LANG": lang, "PYTHONIOENCODING": "utf-8",
                "ALTEXTRACTOR_USERDIR": str(WORK / "user"), "QT_QPA_PLATFORM": "offscreen"})
