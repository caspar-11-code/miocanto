"""Język programu. Polski jest językiem źródłowym: komunikaty powstają po polsku (także te zapisywane w projektach),
a `tr` tłumaczy je w chwili wyświetlania na podstawie `config/lang/<język>.json`.

Klucz słownika to polski napis albo szablon z polami {0}, {1}… („Strona {0} z {1}”). Szablon pasuje do gotowego napisu,
więc przetłumaczy się też komunikat zapisany wcześniej w projekcie. W tłumaczeniu {0|measure|measures} daje liczbę
z odpowiednią formą rzeczownika (po polsku trzy formy: {0|takt|takty|taktów})."""
from __future__ import annotations

import json
import locale
import os
import re
from functools import lru_cache

LANGUAGES = {"pl": "Polski", "en": "English"}
_lang: str | None = None


def system_language() -> str:
    try:
        import ctypes
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return "pl" if lid == 0x15 else "en"
    except (AttributeError, OSError):
        return "pl" if (locale.getlocale()[0] or "").lower().startswith(("pl", "polish")) else "en"


def language() -> str:
    global _lang
    if _lang is None:
        want = os.environ.get("ALTEXTRACTOR_LANG", "")
        if want not in LANGUAGES:
            from .paths import load_settings
            want = load_settings().get("language", "auto")
        _lang = want if want in LANGUAGES else system_language()
    return _lang


def set_language(lang: str | None) -> None:
    """None = ustal na nowo (z ustawień). Napisy ustalone przy imporcie modułów okna wymagają ponownego uruchomienia."""
    global _lang
    _lang = lang
    tr.cache_clear()


@lru_cache
def _catalog(lang: str) -> tuple[dict[str, str], list[tuple[re.Pattern, str]]]:
    from .paths import CONFIG_DIR
    p = CONFIG_DIR / "lang" / f"{lang}.json"
    data: dict[str, str] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    exact = {k: v for k, v in data.items() if not re.search(r"\{\d\}", k)}
    pats = []
    for k in sorted((k for k in data if k not in exact), key=lambda k: -len(re.sub(r"\{\d\}", "", k))):
        bits = re.split(r"\{(\d)\}", k)
        # „takt {0}” ma objąć numer, a nie początek dowolnego zdania
        any_ = r"\S+?" if re.fullmatch(r"\w+ ", "".join(bits[::2])) else ".*?"
        rx = "".join(re.escape(b) if i % 2 == 0 else f"(?P<g{b}>{any_})" for i, b in enumerate(bits))
        pats.append((re.compile(rx, re.S), data[k]))
    return exact, pats


def _plural(lang: str, n: str, forms: list[str]) -> str:
    try:
        k = abs(int(n))
    except ValueError:
        return forms[-1]
    if k == 1:
        return forms[0]
    if lang == "pl" and len(forms) == 3:
        return forms[1] if k % 10 in (2, 3, 4) and k % 100 not in (12, 13, 14) else forms[2]
    return forms[-1]


def _fill(lang: str, template: str, groups: dict[str, str]) -> str:
    def put(m: re.Match) -> str:
        val = groups.get("g" + m.group(1), "")
        if m.group(2):
            return f"{val} {_plural(lang, val, m.group(2)[1:].split('|'))}"
        return tr(val)
    return re.sub(r"\{(\d)((?:\|[^|{}]*)+)?\}", put, template)


def _lookup(lang: str, text: str) -> str | None:
    exact, pats = _catalog(lang)
    if text in exact:
        return exact[text]
    for rx, template in pats:
        m = rx.fullmatch(text)
        if m:
            return _fill(lang, template, m.groupdict())
    return None


def dec(text: str) -> str:
    """Kropka dziesiętna jako przecinek w polskiej wersji."""
    return text.replace(".", ",") if language() == "pl" else text


@lru_cache(maxsize=4096)
def tr(text: str) -> str:
    """Napis w języku programu. Nieznany napis wraca bez zmian (np. tytuł utworu)."""
    lang = language()
    if not isinstance(text, str) or not text.strip():
        return text
    for cand in (text, text.strip()):
        hit = _lookup(lang, cand)
        if hit is not None:
            return hit if cand == text else text.replace(cand, hit, 1)
    if lang != "pl":                         # kilka komunikatów sklejonych w jeden napis
        bits = re.split(r"(\n(?:• |- )?|^(?:• |- )|; | · )", text)
        if len(bits) > 1:
            return "".join(b if i % 2 else tr(b) for i, b in enumerate(bits))
    return text
