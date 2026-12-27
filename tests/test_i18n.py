"""Angielska wersja: komplet tłumaczeń, dopasowanie szablonów i brak polskich resztek w oknach."""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from altextractor.core import i18n

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "altextractor"
EN = json.loads((PKG / "config" / "lang" / "en.json").read_text(encoding="utf-8"))
PL_CHARS = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ„]")
# teksty wyłącznie polskie z własnym angielskim odpowiednikiem, wyrażenia do rozpoznawania nut, dziennik
OWN_ENGLISH = {"prompt_builder.py", "i18n.py"}


@pytest.fixture
def en():
    i18n.set_language("en")
    yield i18n.tr
    i18n.set_language(None)


def _template(n) -> str:
    if isinstance(n, ast.Constant):
        return n.value
    out, i = "", 0
    for v in n.values:
        if isinstance(v, ast.Constant):
            out += v.value
        else:
            out, i = out + "{%d}" % i, i + 1
    return out


def _strings(path: Path):
    """(wiersz, szablon, czy w tr()) – bez dokumentacji, kluczy i fragmentów większych napisów."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip, wrapped = set(), set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body and isinstance(n.body[0], ast.Expr):
            skip.add(id(n.body[0].value))
        if isinstance(n, ast.JoinedStr):
            skip |= {id(v) for v in n.values}
        if isinstance(n, ast.Dict):
            skip |= {id(k) for k in n.keys}
        if isinstance(n, ast.Compare):
            skip |= {id(x) for c in [n.left, *n.comparators] for x in ast.walk(c)}
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name) and f.id == "tr":
                wrapped |= {id(a) for a in n.args}
            if isinstance(f, ast.Attribute) and (
                    f.attr in ("compile", "search", "match", "sub", "startswith", "replace")
                    or isinstance(f.value, ast.Name) and f.value.id == "log"):
                skip |= {id(a) for a in n.args}
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr) or isinstance(n, ast.Constant) and isinstance(n.value, str):
            if id(n) not in skip:
                yield n.lineno, _template(n), id(n) in wrapped


def test_wrapped_strings_are_in_catalog(en):
    missing = []
    for p in PKG.rglob("*.py"):
        for line, s, in_tr in _strings(p):
            if in_tr and s.strip() and s not in EN and s.strip() not in EN and i18n._lookup("en", s.strip()) is None:
                missing.append(f"{p.relative_to(PKG)}:{line}: {s!r}")
    assert not missing, "\n".join(missing)


def test_core_messages_translate(en):
    """Komunikaty z rdzenia (zapisywane po polsku) dają się przetłumaczyć w całości, z wartościami w polach."""
    bad, keys = [], [re.sub(r"\{\d\}", "{}", k) for k in EN]
    for p in PKG.rglob("*.py"):
        if p.name in OWN_ENGLISH or p.parent.name in ("app", "widgets"):
            continue
        for line, s, _ in _strings(p):
            if not PL_CHARS.search(s) or " " not in s.strip():
                continue
            sample = re.sub(r"\{\d\}", "7", s)
            if PL_CHARS.search(en(sample)) and not any(
                    re.sub(r"\{\d\}", "{}", s).strip(" ;–(") in k for k in keys):
                bad.append(f"{p.relative_to(PKG)}:{line}: {s!r}")
    assert not bad, "\n".join(bad)


def test_catalog_fields_match():
    for k, v in EN.items():
        assert set(re.findall(r"\{(\d)", k)) == set(re.findall(r"\{(\d)", v)), k
        assert not PL_CHARS.search(v), v


def test_values_and_plurals(en):
    assert en("1 taktów") == "1 measure" and en("12 taktów") == "12 measures"
    assert en("takt ma dziwną sumę") == "takt ma dziwną sumę"          # szablon „takt {0}” nie łapie zdań
    assert en("suma wartości w takcie 5/4 zamiast 4/4") == "the measure adds up to 5/4 instead of 4/4"
    assert en("skok większy niż oktawa; pusty takt") == "a leap larger than an octave; empty measure"
    assert en("Cicha noc") == "Cicha noc"                               # tytuły zostają


def test_polish_is_unchanged():
    i18n.set_language("pl")
    try:
        for k in EN:
            assert i18n.tr(k) == k
    finally:
        i18n.set_language(None)


def test_output_names(en):
    from altextractor.core.model import file_word, output_basename
    piece = {"title": "Silent Night", "voice": "A"}
    assert f"{output_basename(piece)}_{file_word('wolno')}.mp3" == "Silent_Night_alto_slow.mp3"


def test_english_prompt(en):
    from altextractor.hybrid.json_import import Problem
    from altextractor.hybrid.prompt_builder import build_prompt, correction_prompt
    t = build_prompt("Silent Night", "A", 2) + correction_prompt([Problem(3, "suma wartości w takcie 5/4 zamiast 4/4")])
    assert "ONLY the ALTO part" in t and "measure 3" in t
    assert not PL_CHARS.search(t) and not re.search(r"<(TITLE|VOICE|DESC|CODE|N)>", t)


def test_windows_in_english(tmp_path):
    """Wszystkie okna i 4 pliki wynikowe po angielsku (osobny proces)."""
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "_gui_en.py"), str(tmp_path)], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
    out = tmp_path / "wynik.json"
    assert out.exists(), r.stdout[-3000:] + r.stderr[-3000:]
    d = json.loads(out.read_text(encoding="utf-8"))
    assert not d["bad"] and not d["bad_prompt"], json.dumps([d["bad"], d["bad_prompt"]], ensure_ascii=False, indent=1)
    assert d["count"] > 250
    for end in ("_alto_tempo.mp3", "_alto_slow.mp3", "_alto_score.pdf", "_alto.mid"):
        assert any(f.endswith(end) for f in d["files"]), d["files"]
