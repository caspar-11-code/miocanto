"""Tryb hybrydowy: prompt do odczytu (spec p. 4c, edytowalny w ustawieniach), schemat odpowiedzi (p. 4d)
i krótki prompt poprawkowy tylko dla złych taktów (oszczędność tokenów)."""
from __future__ import annotations

from ..core.i18n import language, tr
from ..core.model import VOICE_NAMES_PL
from . import prompt_en

DEFAULT_PROMPT = """Jesteś ekspertem od odczytu nut chóralnych. Na obrazach jest utwór "<TYTUŁ>" (stron: <N>; numery taktów dopisane na czerwono).
Zadanie: odczytaj WYŁĄCZNIE głos <GŁOS> (<OPIS>) we wszystkich taktach, plus tekst pod tym głosem.
Zasady:
- Tonacja, metrum, oznaczenia tempa, repetycje, volty, segno, Fine, D.S./D.C. – podaj w polach "form" i "measures".
- Czytaj wprost z obrazów. Nie uruchamiaj kodu, nie szukaj utworu w internecie i nie uzupełniaj nut z pamięci.
- Każdy takt to jeden napis z nutami w notacji LilyPond z bezwzględną oktawą (c' = C4, a' = A4), oddzielonymi spacją, np. "r4 g'4 fis'8. g'16"; "R1" = pauza całotaktowa. W polu "syl" sylaby po kolei, po jednej na każdą nutę bez pauz ("Glo- ri- _ a"; "_" = przedłużenie poprzedniej sylaby).
- Znaki przykluczowe uwzględnij w nazwach nut (w G-dur pisz fis, nie f).
- Suma wartości w każdym takcie musi odpowiadać metrum (z wyjątkiem przedtaktu – oznacz go).
- Jeśli w takcie, w którym <GŁOS> pauzuje, śpiewają inne głosy, podaj w "cues" ich najwyższą linię uproszczoną (tylko wysokości i rytm), żeby było słychać wejście.
- Nie zgaduj po cichu: takt niepewny oznacz "confidence": "low" (albo "medium") z krótką notatką w "note". Pewnych nie oznaczaj.
- Zwróć TYLKO jeden blok JSON zgodny ze schematem, bez komentarzy, jeden takt w jednym wierszu. Jeśli odpowiedź się nie mieści, skończ na całym takcie."""

VOICE_DESC = {
    "S": "górne nuty / laseczki w górę na pięciolinii z kluczem wiolinowym wspólnej z altem; "
         "jeśli sopran ma własną pięciolinię – pięciolinia oznaczona S / Soprano",
    "A": "dolne nuty / laseczki w dół na pięciolinii z kluczem wiolinowym, pod sopranem; "
         "jeśli alt ma własną pięciolinię – pięciolinia oznaczona A / Alto",
    "T": "górne nuty / laseczki w górę na pięciolinii z kluczem basowym wspólnej z basem; "
         "jeśli tenor ma własną pięciolinię – pięciolinia oznaczona T / Tenore (klucz wiolinowy z ósemką = oktawę niżej)",
    "B": "dolne nuty / laseczki w dół na pięciolinii z kluczem basowym, pod tenorem; "
         "jeśli bas ma własną pięciolinię – pięciolinia oznaczona B / Basso",
}

SCHEMA = """Schemat odpowiedzi (JSON):
{
  "title": "<TYTUŁ>",
  "voice": "<KOD>",
  "pages": <N>,
  "clef": "treble",
  "form": {"repeats": [[1, 8]], "segno": 9, "fine": 18, "ds_al_fine_at": 27, "notes": "brak oznaczenia Fine – przyjęto t. 18"},
  "measures": [
    {"n": 1, "key": "g major", "time": "4/4", "tempo": {"text": "Andante", "bpm": null},
     "events": "R1", "cues": "g'4 a'4 b'2"},
    {"n": 2, "events": "r4 g'4 fis'4 g'8. g'16", "syl": "Chri- stus na- tus", "dynamics": "f"},
    {"n": 3, "events": "fis'4 g'2~ g'4!", "syl": "est, _ _", "confidence": "low", "note": "dolna nuta akordu słabo widoczna"}
  ],
  "lyrics_extra_verses": [["2.", "Lu-", "bo", "…"]]
}
Uwagi do schematu:
- "key" i "time" podaj w pierwszym takcie i przy każdej zmianie; "clef": treble / treble_8 / bass – klucz głosu.
- Powtórka z voltami: {"start": 1, "end": 12, "endings": [[9, 10], [11, 12]]} w "repeats" (zakresy 1. i 2. volty); sprawdź kreski z dwiema kropkami przy każdej linii taktowej.
- Łuk legato (różne wysokości): "(" przy pierwszej i ")" przy ostatniej nucie ("e'4(", "g'4)").
- "n" – kolejny numer taktu od 1 (przedtakt: "n": 0 i "partial": true). Czerwone numery na obrazach dorysowano automatycznie jako pomoc – rozstrzyga rzeczywista kreska taktowa w nutach; obrazy bez numerów ponumeruj sam, kontynuując numerację.
- Łuk wiązania: "~" na końcu nuty ("g'2~"); fermata: "!" na końcu nuty ("g'4!"); akord (divisi): "<f' a'>4".
- Tylko takt z triolą zapisz dłużej, jako listę: "events": ["g'4", {"lily": "a'8", "tuplet": "3/2"}, {"lily": "b'8", "tuplet": "3/2"}, {"lily": "c''8", "tuplet": "3/2"}, "r2"].
- Dalsze zwrotki: "lyrics_extra_verses" – lista zwrotek, każda: etykieta i sylaby kolejnych nut (w tej samej kolejności co sylaby zwrotki 1).
- Dopiski długopisem/ołówkiem (palcowania, uwagi dyrygenta) – pomiń."""

TIPS_CHAT = ("Wskazówki: jeden czat na jeden utwór · polecenie i wszystkie obrazy w jednej wiadomości (w kolejności "
             "nazw plików) · bez dodatkowych pytań · wklej tu odpowiedź w całości, program sam znajdzie w niej nuty.")


ONLY_JSON = "Zwróć wynik wyłącznie jako jeden blok JSON zgodny ze schematem z pierwszej wiadomości, bez komentarzy."


def _text(name: str):
    """Tekst w języku programu (polski w tym pliku, angielski w prompt_en)."""
    return globals()[name] if language() == "pl" else getattr(prompt_en, name)


def default_prompt() -> str:
    return _text("DEFAULT_PROMPT")


def tips_chat() -> str:
    return _text("TIPS_CHAT")


def only_json() -> str:
    return _text("ONLY_JSON")


def voice_name(code: str) -> str:
    return tr(VOICE_NAMES_PL.get(code, code)).upper()


def build_prompt(title: str, voice: str, pages: int, images: list | None = None, template: str | None = None) -> str:
    """Prompt odczytu: szablon (domyślny albo z ustawień) + lista obrazów + schemat odpowiedzi."""
    t = (template or "").strip() or default_prompt()
    vals = {("<TYTUŁ>", "<TITLE>"): title or tr("bez tytułu"), ("<N>",): str(pages),
            ("<GŁOS>", "<VOICE>"): voice_name(voice), ("<OPIS>", "<DESC>"): _text("VOICE_DESC").get(voice, ""),
            ("<KOD>", "<CODE>"): voice}
    rep = {k: v for keys, v in vals.items() for k in keys}
    for k, v in rep.items():
        t = t.replace(k, v)
    if images and all(im.first_measure is None for im in images):
        t = t.replace("; numery taktów dopisane na czerwono", "; takty licz od 1 według kresek taktowych")
        t = t.replace("; measure numbers added in red", "; count the measures from 1 by the bar lines")
    parts = [t]
    if images:
        lines = []
        for k, im in enumerate(images, 1):
            lab = tr(im.label)
            if im.first_measure is None:
                lab += tr(" (bez numerów taktów)")
            lines.append("  " + tr(f"obraz {k}") + f": {lab}")
        parts.append(tr("Obrazy (w tej kolejności):") + "\n" + "\n".join(lines))
    schema = _text("SCHEMA")
    for k, v in rep.items():
        schema = schema.replace(k, v)
    parts.append(schema)
    return "\n\n".join(parts)


def continue_prompt(last: int) -> str:
    """Odpowiedź urwała się po takcie `last`: poproś tylko o dalszy ciąg."""
    if language() != "pl":
        return (f"The answer broke off after measure {last}. Give the remaining measures, starting with measure {last + 1}, "
                'as one JSON block: {"measures": [ … ]}, in the same notation. Do not repeat the earlier measures.')
    return (f"Odpowiedź urwała się po takcie {last}. Podaj dalsze takty, zaczynając od taktu {last + 1}, jako jeden blok "
            'JSON: {"measures": [ … ]}, w tym samym zapisie. Nie powtarzaj wcześniejszych taktów.')


def correction_prompt(problems: list, title: str = "") -> str:
    """Krótki prompt poprawkowy: tylko złe takty (spec p. 4a)."""
    by_n: dict = {}
    general = []
    for p in problems:
        if p.n is None:
            general.append(tr(p.text))
        else:
            by_n.setdefault(p.n, []).append(tr(p.text))
    lines = ["- " + tr(f"takt {n}") + ": " + "; ".join(texts) for n, texts in by_n.items()]
    lines += [f"- {t}" for t in general]
    ns = ", ".join(str(n) for n in by_n)
    if language() != "pl":
        head = "The reading" + (f' of "{title}"' if title else "") + " contains errors:"
        tail = (f"Correct ONLY these measures ({ns}) – check them on the pictures again – and return one JSON block: "
                '{"measures": [ … only the corrected measures, each with the "n" field … ]}. '
                "Do not repeat the other measures." if by_n else "Correct this and return the whole JSON block again.")
        return "\n".join([head, *lines, "", tail])
    head = "W odczycie" + (f' utworu "{title}"' if title else "") + " są błędy:"
    tail = (f"Popraw TYLKO te takty ({ns}) – sprawdź je ponownie na obrazach – i zwróć jeden blok JSON: "
            '{"measures": [ … tylko poprawione takty, każdy z polem "n" … ]}. Nie powtarzaj pozostałych taktów.'
            if by_n else "Popraw to i zwróć ponownie cały blok JSON.")
    return "\n".join([head, *lines, "", tail])
