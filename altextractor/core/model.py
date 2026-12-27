"""Wewnętrzny model utworu – format JSON z p. 4d specyfikacji.

Utwór to zwykły słownik JSON (łatwy do zapisu, edycji i wymiany z czatem/API).
Ten moduł dostarcza parser tokenów LilyPond (pole "lily" zdarzeń), arytmetykę
wartości rytmicznych i kontekst taktów (tonacja, metrum, tempo dziedziczone).

Rozszerzenia względem przykładu z p. 4d (wszystkie opcjonalne):
- utwór: "composer", "poet", "subtitle", "clef" (treble/treble_8/bass), "source"
- takt: "partial" (takt niepełny bez własnego numeru, np. n=14.5), "mark" (tekst nad taktem),
        "bar" (np. "|." lub "||"), "flags" (lista flag walidacji), "dynamics"
- zdarzenie: "fermata": true lub liczba (współczynnik wydłużenia), "tuplet": "3/2",
             "dyn" (dynamika przy nucie), "flag" (podejrzana nuta)
- "lyrics_extra_verses": [["2.", sylaba, ...]] – sylaby kolejnych zwrotek przypisane do
  kolejnych "miejsc na sylabę" (każda nuta niebędąca pauzą ani kontynuacją łuku
  wiązania), "_" = melizmat, "" = brak sylaby.
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterator

from .i18n import language, tr

VOICES = {"S": "sopran", "A": "alt", "T": "tenor", "B": "bas"}
VOICE_NAMES_PL = {"S": "Sopran", "A": "Alt", "T": "Tenor", "B": "Bas"}
# końcówki nazw plików wynikowych w języku programu
FILE_WORDS = {"pl": {"tempo": "tempo", "wolno": "wolno", "nuty": "nuty", "Utwor": "Utwor",
                    "film": "na_telefon", "film_wolno": "na_telefon_wolno"},
              "en": {"tempo": "tempo", "wolno": "slow", "nuty": "score", "Utwor": "Piece",
                    "film": "phone", "film_wolno": "phone_slow"}}

STEPS = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
ALTER = {"": 0, "is": 1, "isis": 2, "es": -1, "s": -1, "eses": -2, "ses": -2}
ACC_NAME = {0: "", 1: "is", 2: "isis", -1: "es", -2: "eses"}

_PITCH = r"[a-g](?:isis|is|eses|es|ses|s)?[',]*[!?]?"
TOKEN_RE = re.compile(
    r"""^(?:
        <(?P<chord>[^>]*)>
      | (?P<pitch>[a-g](?:isis|is|eses|es|ses|s)?)(?P<oct>[',]*)(?P<caut>[!?]?)
      | (?P<rest>[rRs])
    )
    (?P<dur>\\breve|\\longa|128|64|32|16|8|4|2|1)?
    (?P<dots>\.*)
    (?:\*(?P<mul>\d+(?:/\d+)?))?
    (?P<tail>.*)$""",
    re.X | re.S,
)
PITCH_RE = re.compile(r"(?P<step>[a-g])(?P<acc>isis|is|eses|es|ses|s)?(?P<oct>[',]*)")
DYN_RE = re.compile(r"[\^_-]?\\(?P<d>ppp|pp|p|mp|mf|fff|ff|f|sfz|sfp|sf|fp|rfz)(?![a-zA-Z])")
FERMATA_RE = re.compile(r"[\^_-]?\\fermata(?![a-zA-Z])")
HAIRPIN_RE = re.compile(r"\\[<>!]")


class ModelError(ValueError):
    pass


# ---------------------------------------------------------------- wysokości
def pitch_to_midi(text: str) -> int:
    """'c'' -> 60 (c' = C4), 'fis'' -> 66, 'bes' -> 58, 'b' -> 59."""
    m = PITCH_RE.fullmatch(text.rstrip("!?"))
    if not m:
        raise ModelError(f"Nieznana wysokość: {text!r}")
    octs = m.group("oct") or ""
    return 48 + STEPS[m.group("step")] + ALTER[m.group("acc") or ""] + 12 * (octs.count("'") - octs.count(","))


def midi_to_pitch(midi: int, prefer_flats: bool = False) -> str:
    """60 -> "c'", 61 -> "cis'" (albo "des'" przy prefer_flats)."""
    pc = midi % 12
    sharps = ["c", "cis", "d", "dis", "e", "f", "fis", "g", "gis", "a", "ais", "b"]
    flats = ["c", "des", "d", "es", "e", "f", "ges", "g", "as", "a", "bes", "b"]
    name = (flats if prefer_flats else sharps)[pc]
    octave = midi // 12 - 1  # C4 = 60 -> 4
    marks = octave - 3
    return name + ("'" * marks if marks > 0 else "," * (-marks))


def pitch_parts(text: str) -> tuple[str, int, int]:
    """'fis'' -> ('f', +1, 4)  (krok, alteracja, oktawa naukowa)."""
    m = PITCH_RE.fullmatch(text.rstrip("!?"))
    if not m:
        raise ModelError(f"Nieznana wysokość: {text!r}")
    octs = m.group("oct") or ""
    return m.group("step"), ALTER[m.group("acc") or ""], 3 + octs.count("'") - octs.count(",")


def make_pitch(step: str, alter: int, octave: int) -> str:
    marks = octave - 3
    return step + ACC_NAME[alter] + ("'" * marks if marks > 0 else "," * (-marks))


# ---------------------------------------------------------------- rytm
def dur_from_text(dur: str | None, dots: str = "", mul: str | None = None) -> Fraction:
    """Wartość w ćwierćnutach: '4' -> 1, '8.' -> 3/4, '1' -> 4, '2.' -> 3."""
    if not dur:
        raise ModelError("Brak wartości rytmicznej")
    base = {"\\breve": Fraction(8), "\\longa": Fraction(16)}.get(dur)
    if base is None:
        base = Fraction(4, int(dur))
    total = base
    add = base
    for _ in dots:
        add /= 2
        total += add
    if mul:
        total *= Fraction(mul)
    return total


def dur_to_text(q: Fraction) -> str | None:
    """Odwrotność dur_from_text dla wartości prostych i z kropkami (None, jeśli się nie da)."""
    for base_txt, base in (("1", 4), ("2", 2), ("4", 1), ("8", Fraction(1, 2)), ("16", Fraction(1, 4)),
                           ("32", Fraction(1, 8)), ("64", Fraction(1, 16)), ("\\breve", 8)):
        base = Fraction(base)
        if q == base:
            return base_txt
        if q == base * Fraction(3, 2):
            return base_txt + "."
        if q == base * Fraction(7, 4):
            return base_txt + ".."
    return None


def split_duration(q: Fraction) -> list[str]:
    """Rozbij dowolną wartość na listę wartości zapisywalnych (do łączenia łukami)."""
    out: list[str] = []
    rest = Fraction(q)
    for base in (Fraction(4), Fraction(3), Fraction(2), Fraction(3, 2), Fraction(1), Fraction(3, 4),
                 Fraction(1, 2), Fraction(3, 8), Fraction(1, 4), Fraction(1, 8), Fraction(1, 16)):
        while rest >= base:
            out.append(dur_to_text(base))
            rest -= base
    if rest:
        raise ModelError(f"Nie da się zapisać wartości {q}")
    return out


def time_to_quarters(time: str) -> Fraction:
    num, den = time.split("/")
    return Fraction(int(num) * 4, int(den))


def beats_of_time(time: str) -> tuple[int, Fraction]:
    """(liczba uderzeń odliczania, długość uderzenia w ćwierćnutach)."""
    num, den = (int(x) for x in time.split("/"))
    if den == 8 and num % 3 == 0 and num > 3:
        return num // 3, Fraction(3, 2)
    return num, Fraction(4, den)


# ---------------------------------------------------------------- tokeny
@dataclass
class Ev:
    """Sparsowane zdarzenie (nuta, akord, pauza)."""
    kind: str                     # note | chord | rest | mrest | skip
    pitches: list[str] = field(default_factory=list)   # nazwy LilyPond, np. "fis'"
    dur: Fraction = Fraction(0)   # w ćwierćnutach, z uwzględnieniem trioli
    dur_text: str = ""            # np. "8." (bez mnożnika)
    mul: str | None = None
    tie: bool = False
    slur_start: bool = False
    slur_end: bool = False
    fermata: bool = False
    fermata_factor: float | None = None
    dyn: str | None = None
    extra: str = ""               # pozostały tekst LilyPond (markup, artykulacja)
    syl: str | None = None
    tuplet: str | None = None
    flag: str | None = None
    src: dict = field(default_factory=dict)

    @property
    def is_rest(self) -> bool:
        return self.kind in ("rest", "mrest", "skip")

    @property
    def midis(self) -> list[int]:
        return [pitch_to_midi(p) for p in self.pitches]


def parse_token(token: str, prev_dur: tuple[str, str] | None = None) -> Ev:
    tok = token.strip()
    m = TOKEN_RE.match(tok)
    if not m:
        raise ModelError(f"Nie rozumiem zapisu {token!r}")
    dur, dots = m.group("dur"), m.group("dots") or ""
    if not dur:
        if prev_dur is None:
            raise ModelError(f"Brak wartości rytmicznej w {token!r}")
        dur, dots = prev_dur if not dots else (prev_dur[0], dots)
    ev = Ev(kind="note")
    if m.group("chord") is not None:
        ev.kind = "chord"
        ev.pitches = re.findall(_PITCH, m.group("chord"))
        ev.pitches = [p.rstrip("!?") for p in ev.pitches]
        if not ev.pitches:
            raise ModelError(f"Pusty akord w {token!r}")
    elif m.group("pitch"):
        ev.pitches = [m.group("pitch") + (m.group("oct") or "")]
    else:
        ev.kind = {"r": "rest", "R": "mrest", "s": "skip"}[m.group("rest")]
    ev.dur_text = dur + dots
    ev.mul = m.group("mul")
    ev.dur = dur_from_text(dur, dots, ev.mul)
    tail = m.group("tail") or ""
    if FERMATA_RE.search(tail):
        ev.fermata = True
        tail = FERMATA_RE.sub("", tail)
    dm = DYN_RE.search(tail)
    if dm:
        ev.dyn = dm.group("d")
        tail = DYN_RE.sub("", tail, count=1)
    # znaki łuków/belek tylko poza tekstem w cudzysłowie (markup może zawierać nawiasy)
    parts = re.split(r'("(?:[^"\\]|\\.)*")', tail)
    for k in range(0, len(parts), 2):
        seg = parts[k]
        if "~" in seg:
            ev.tie = True
            seg = seg.replace("~", "")
        if re.search(r"(?<!\\)\(", seg):
            ev.slur_start = True
            seg = re.sub(r"(?<!\\)\(", "", seg)
        if re.search(r"(?<!\\)\)", seg):
            ev.slur_end = True
            seg = re.sub(r"(?<!\\)\)", "", seg)
        parts[k] = seg.replace("[", "").replace("]", "")
    ev.extra = "".join(parts).strip()
    for p in ev.pitches:
        pitch_to_midi(p)  # walidacja
    return ev


def event_from_json(e: dict, prev_dur: tuple[str, str] | None = None) -> Ev:
    ev = parse_token(e["lily"], prev_dur)
    ev.src = e
    ev.syl = e.get("syl")
    f = e.get("fermata")
    if f:
        ev.fermata = True
        if isinstance(f, (int, float)) and not isinstance(f, bool):
            ev.fermata_factor = float(f)
    if e.get("dyn"):
        ev.dyn = e["dyn"]
    if e.get("tie"):
        ev.tie = True
    if e.get("tuplet"):
        ev.tuplet = e["tuplet"]
        a, b = (int(x) for x in str(e["tuplet"]).split("/"))
        ev.dur = ev.dur * Fraction(b, a)
    ev.flag = e.get("flag")
    return ev


def ev_to_token(ev: Ev, with_fermata: bool = True) -> str:
    """Zbuduj token LilyPond z obiektu Ev (po edycji w GUI)."""
    if ev.kind == "chord":
        head = "<" + " ".join(ev.pitches) + ">"
    elif ev.kind == "note":
        head = ev.pitches[0]
    else:
        head = {"rest": "r", "mrest": "R", "skip": "s"}[ev.kind]
    t = head + ev.dur_text + (f"*{ev.mul}" if ev.mul else "")
    if ev.tie:
        t += "~"
    if ev.slur_start:
        t += "("
    if ev.slur_end:
        t += ")"
    if with_fermata and ev.fermata:
        t += "\\fermata"
    if ev.extra:
        t += ev.extra if ev.extra[0] in "^_-\\" else " " + ev.extra
    return t


def parse_events(events: list[dict]) -> list[Ev]:
    out, prev = [], None
    for e in events:
        ev = event_from_json(e, prev)
        prev = (ev.dur_text.rstrip("."), ev.dur_text[len(ev.dur_text.rstrip(".")):])
        out.append(ev)
    return out


# ---------------------------------------------------------------- tonacja
KEY_ALIASES = {"major": "major", "dur": "major", "maj": "major", "minor": "minor", "moll": "minor",
               "min": "minor"}
ENGLISH_TO_LILY = {"c": "c", "c#": "cis", "db": "des", "d": "d", "d#": "dis", "eb": "es", "e": "e", "f": "f",
                   "f#": "fis", "gb": "ges", "g": "g", "g#": "gis", "ab": "as", "a": "a", "a#": "ais",
                   "bb": "bes", "b": "b", "cb": "ces", "h": "b", "fb": "fes", "e#": "eis", "b#": "bis"}
# znaki przykluczowe: tonika durowa -> liczba krzyżyków (+) / bemoli (-)
MAJOR_FIFTHS = {"c": 0, "g": 1, "d": 2, "a": 3, "e": 4, "b": 5, "fis": 6, "cis": 7,
                "f": -1, "bes": -2, "es": -3, "as": -4, "des": -5, "ges": -6, "ces": -7}
MINOR_FIFTHS = {"a": 0, "e": 1, "b": 2, "fis": 3, "cis": 4, "gis": 5, "dis": 6, "ais": 7,
                "d": -1, "g": -2, "c": -3, "f": -4, "bes": -5, "es": -6, "as": -7}


def parse_key(key: str) -> tuple[str, str]:
    """'g major' / 'G-dur' / 'Bb major' / '\\key bes \\major' -> ('g', 'major')."""
    k = key.strip().replace("\\key", "").replace("\\", " ").replace("-", " ").strip()
    parts = k.split()
    if not parts:
        raise ModelError(f"Nieznana tonacja: {key!r}")
    tonic = parts[0]
    mode = KEY_ALIASES.get(parts[1].lower(), "major") if len(parts) > 1 else "major"
    low = tonic.lower()
    if low in MAJOR_FIFTHS or low in MINOR_FIFTHS or low in ("ees", "aes"):
        tonic = {"ees": "es", "aes": "as"}.get(low, low)
    elif low in ENGLISH_TO_LILY:
        tonic = ENGLISH_TO_LILY[low]
    else:
        raise ModelError(f"Nieznana tonacja: {key!r}")
    if len(parts) == 1 and tonic[0].islower() and key.strip()[0].islower() and "dur" not in key and "major" not in key:
        pass
    return tonic, mode


def key_fifths(key: str) -> int:
    tonic, mode = parse_key(key)
    table = MAJOR_FIFTHS if mode == "major" else MINOR_FIFTHS
    if tonic not in table:
        raise ModelError(f"Nietypowa tonacja: {key!r}")
    return table[tonic]


def fifths_to_key(fifths: int, mode: str = "major") -> str:
    table = MAJOR_FIFTHS if mode == "major" else MINOR_FIFTHS
    for tonic, f in table.items():
        if f == fifths:
            return f"{tonic} {mode}"
    raise ModelError(f"Zła liczba znaków: {fifths}")


def key_signature_alters(key: str) -> dict[str, int]:
    """Znaki przykluczowe jako {krok: alteracja}, np. G-dur -> {'f': 1}."""
    f = key_fifths(key)
    sharps_order, flats_order = "fcgdaeb", "beadgcf"
    if f >= 0:
        return {s: 1 for s in sharps_order[:f]}
    return {s: -1 for s in flats_order[:-f]}


# ---------------------------------------------------------------- utwór
def measure_label(n: Any) -> str:
    if isinstance(n, float) and n.is_integer():
        n = int(n)
    return str(n)


def is_numbered(meas: dict) -> bool:
    n = meas.get("n")
    return not meas.get("partial") and (isinstance(n, int) or (isinstance(n, float) and n.is_integer()))


@dataclass
class MeasureCtx:
    index: int
    meas: dict
    key: str
    time: str
    events: list[Ev]
    tempo_text: str | None
    tempo_bpm: float | None


def iter_measures(piece: dict) -> Iterator[MeasureCtx]:
    key = piece.get("key", "c major")
    time = piece.get("time", "4/4")
    for i, meas in enumerate(piece["measures"]):
        key = meas.get("key", key)
        time = meas.get("time", time)
        tempo = meas.get("tempo") or {}
        yield MeasureCtx(i, meas, key, time, parse_events(meas.get("events", [])),
                         tempo.get("text"), tempo.get("bpm"))


def measure_length(events: list[Ev]) -> Fraction:
    return sum((e.dur for e in events), Fraction(0))


def index_by_number(piece: dict) -> dict:
    out = {}
    for i, m in enumerate(piece["measures"]):
        n = m.get("n")
        out[n] = i
        if isinstance(n, float) and n.is_integer():
            out[int(n)] = i
    return out


def lyric_slots(events: list[Ev], in_tie: bool = False) -> tuple[list[int], bool]:
    """Indeksy zdarzeń, które przyjmują sylabę (nuty, nie pauzy, nie kontynuacje łuku wiązania)."""
    slots = []
    for i, e in enumerate(events):
        if e.is_rest:
            in_tie = False
            continue
        if not in_tie:
            slots.append(i)
        in_tie = e.tie
    return slots, in_tie


def all_lyric_slots(piece: dict) -> list[tuple[int, int]]:
    """[(indeks taktu, indeks zdarzenia)] dla całego utworu (w zapisie, bez rozwijania repetycji)."""
    out, in_tie = [], False
    for mc in iter_measures(piece):
        slots, in_tie = lyric_slots(mc.events, in_tie)
        out.extend((mc.index, j) for j in slots)
    return out


def ascii_slug(text: str, maxlen: int = 60) -> str:
    """Tytuł -> nazwa pliku bez polskich znaków: 'Nocnej chwili' -> 'Nocnej_chwili'."""
    t = text.replace("ł", "l").replace("Ł", "L")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii")
    t = re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")
    return (t[:maxlen].rstrip("_")) or "Utwor"


def output_basename(piece: dict) -> str:
    voice = VOICES.get(piece.get("voice", "A"), "alt")
    return f"{ascii_slug(piece.get('title') or file_word('Utwor'))}_{tr(voice)}"


def file_word(key: str) -> str:
    return FILE_WORDS[language()][key]


def load_piece(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_piece(piece: dict, path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(piece, f, ensure_ascii=False, indent=1)


def clone(piece: dict) -> dict:
    return copy.deepcopy(piece)


def count_sounding_notes(events: list[Ev], in_tie: bool = False) -> tuple[int, bool]:
    """Liczba nut MIDI (nuty połączone łukiem wiązania liczą się raz)."""
    n = 0
    for e in events:
        if e.is_rest:
            in_tie = False
            continue
        if not in_tie:
            n += 1
        in_tie = e.tie
    return n, in_tie
