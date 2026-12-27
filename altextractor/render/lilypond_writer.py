"""Generator pliku LilyPond (.ly) z modelu JSON i składanie PDF.

PDF zawiera: tytuł, klucz, tonację, metrum, numery taktów zgodne z oryginałem, tekst wszystkich
zwrotek (myślniki, linie melizmatów), dynamikę, oznaczenia tempa, repetycje/volty/segno/Fine/D.S.
w zapisie jak w oryginale, ambitus na początku.
"""
from __future__ import annotations

import re
import shutil
import tempfile
import textwrap
from fractions import Fraction
from pathlib import Path

from ..core.form_expand import _build_repeats
from ..appinfo import APP_NAME
from ..core.i18n import tr
from ..core.model import (VOICE_NAMES_PL, Ev, all_lyric_slots, dur_to_text, ev_to_token, index_by_number,
                          is_numbered, iter_measures, measure_label, parse_key, time_to_quarters)
from ..core.performance import TempoWords
from .audio import run_tool
from ..core.paths import tool

CLEFS = {"S": "treble", "A": "treble", "T": "treble_8", "B": "bass"}


def lq(text: str) -> str:
    """Tekst w cudzysłowie LilyPond."""
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _moment(q: Fraction) -> str:
    # LilyPond >= 2.25: measureLength to liczba wymierna (część całej nuty)
    w = Fraction(q) / 4
    return f"#{w.numerator}/{w.denominator}"


def _partial_spec(q: Fraction) -> str:
    t = dur_to_text(Fraction(q))
    if t:
        return t
    k = Fraction(q) * 4
    if k.denominator == 1:
        return f"16*{k.numerator}"
    k = Fraction(q) * 8
    return f"32*{k.numerator}/{k.denominator}" if k.denominator != 1 else f"32*{k.numerator}"


def _meas_len(mc) -> Fraction:
    sig = time_to_quarters(mc.time)
    total = Fraction(0)
    for e in mc.events:
        total += sig if (e.kind == "mrest" and not e.mul) else e.dur
    return total


SAFE_WORD = re.compile(r'[^\s\d"\\{}#$=<>%]+')


def lyric_token(s: str) -> str:
    if "~" in s:
        # elizja (łuk pod tekstem) działa tylko w słowie bez cudzysłowu
        if SAFE_WORD.fullmatch(s):
            return s
        return lq(s.replace("~", " "))
    return lq(s)


def build_lyrics(syls: list[str | None]) -> str:
    """Lista sylab dla kolejnych miejsc -> tekst \\lyricmode."""
    out = []
    n = len(syls)
    for i, s in enumerate(syls):
        if s is None or s == "":
            out.append("\\skip 1")
            continue
        if s == "_":
            out.append("_")
            continue
        text = s
        hyphen = text.endswith("-") and len(text) > 1
        if hyphen:
            text = text[:-1]
        tok = lyric_token(text)
        if hyphen:
            tok += " --"
        elif i + 1 < n and syls[i + 1] == "_":
            tok += " __"
        out.append(tok)
    # łamanie wierszy dla czytelności pliku
    lines, cur = [], []
    for t in out:
        cur.append(t)
        if len(cur) >= 12:
            lines.append(" ".join(cur))
            cur = []
    if cur:
        lines.append(" ".join(cur))
    return "\n    ".join(lines)


PAPER = """  #(set-paper-size "a4")
  top-margin = 12\\mm
  bottom-margin = 12\\mm
  left-margin = 15\\mm
  right-margin = 15\\mm
  indent = 0
  ragged-last-bottom = ##t
  markup-system-spacing.padding = #3"""
# film na telefon: wąska kartka bez podziału na strony (jeden długi pas nut)
PHONE_PAPER = """  #(set-paper-size '(cons (* 92 mm) (* 160 mm)))
  page-breaking = #ly:one-page-breaking
  top-margin = 5\\mm
  bottom-margin = 10\\mm
  left-margin = 4\\mm
  right-margin = 4\\mm
  indent = 0
  ragged-last = ##f
  system-system-spacing.padding = #3
  markup-system-spacing.padding = #3"""


def piece_to_ly(piece: dict, settings: dict | None = None, phone: str | None = None) -> str:
    """phone: podtytuł filmu na telefon; każda nuta dostaje wtedy własny wiersz z numerem („%@takt,nuta”),
    po którym program odnajduje jej położenie w gotowych nutach."""
    settings = settings or {}
    words = TempoWords()
    voice = piece.get("voice", "A")
    clef = piece.get("clef") or CLEFS.get(voice, "treble")
    ctxs = list(iter_measures(piece))
    form = piece.get("form") or {}
    idx = index_by_number(piece)
    warnings: list[str] = []
    n_meas = len(ctxs)

    # --- repetycje / volty: co wstawić przed i po takcie
    before: dict[int, list[str]] = {i: [] for i in range(n_meas)}
    after: dict[int, list[str]] = {i: [] for i in range(n_meas)}
    for r in _build_repeats(piece, idx, warnings):
        before[r.start].insert(0, f"\\repeat volta {r.times} {{")
        after[r.body_end].append("}")
        if r.endings:
            before[r.endings[0][0]].insert(0, "\\alternative {")
            for a, b in r.endings:
                before[a].append("{")
                after[b].append("}")
            after[r.endings[-1][1]].append("}")

    def at(key):
        v = form.get(key)
        return idx.get(v) if v is not None else None

    segno, fine, coda, to_coda = at("segno"), at("fine"), at("coda"), at("to_coda")
    jump_text, jump_at = None, None
    for key, txt in (("ds_al_fine_at", "D.S. al Fine"), ("dc_al_fine_at", "D.C. al Fine"),
                     ("ds_al_coda_at", "D.S. al Coda"), ("dc_al_coda_at", "D.C. al Coda"),
                     ("ds_at", "D.S."), ("dc_at", "D.C.")):
        if form.get(key) is not None:
            jump_text, jump_at = txt, idx.get(form[key])
            break

    bar_mode = settings.get("bar_numbers", "every")
    body: list[str] = []
    cur_key = cur_time = None
    lily_bar: int | None = 1
    for mc in ctxs:
        i, meas = mc.index, mc.meas
        pre: list[str] = list(before[i])
        if mc.key != cur_key:
            tonic, mode = parse_key(mc.key)
            pre.append(f"\\key {tonic} \\{mode}")
            cur_key = mc.key
        if mc.time != cur_time:
            pre.append(f"\\time {mc.time}")
            cur_time = mc.time
        sig = time_to_quarters(mc.time)
        length = _meas_len(mc)
        partial = bool(meas.get("partial")) or (Fraction(0) < length < sig)
        restore_len = False
        if i == 0 and partial:
            pre.append(f"\\partial {_partial_spec(length)}")
            lily_bar = None
        elif partial or length > sig:
            pre.append(f"\\set Timing.measureLength = {_moment(length)}")
            restore_len = True
            if partial and not is_numbered(meas):
                pre.append("\\once \\override Score.BarNumber.break-visibility = ##(#f #f #f)")
        if is_numbered(meas) and not (i == 0 and partial):
            want = int(meas["n"])
            if lily_bar != want:
                pre.append(f"\\set Score.currentBarNumber = #{want}")
                lily_bar = want
        if i == 0 and not partial and bar_mode == "every":
            pre.append('\\bar ""')
        if segno == i:
            pre.append('\\mark \\markup \\musicglyph "scripts.segno"')
        if coda == i:
            pre.append('\\mark \\markup \\musicglyph "scripts.coda"')

        first_marks: list[str] = []
        if mc.tempo_text:
            r = words.lookup(mc.tempo_text)
            if r is not None and r[0] in ("rel", "restore"):
                first_marks.append(f"^\\markup \\italic {lq(mc.tempo_text)}")
            else:
                pre.append(f"\\tempo {lq(mc.tempo_text)}")
        if meas.get("mark"):
            first_marks.append(f"^\\markup \\italic {lq(meas['mark'])}")
        last_marks: list[str] = []
        if fine == i:
            last_marks.append('^\\markup \\italic \\bold "Fine"')
        if to_coda == i:
            last_marks.append('^\\markup { \\italic "To Coda" \\musicglyph "scripts.coda" }')

        toks: list[str] = []
        dyn_pending = meas.get("dynamics")
        tuplet_open = None
        evs = mc.events
        for j, ev in enumerate(evs):
            t = ev_to_token(ev)
            if ev.dyn:
                t += f"\\{ev.dyn}"
            elif dyn_pending and not ev.is_rest:
                t += f"\\{dyn_pending}"
                dyn_pending = None
            if j == 0 and first_marks:
                t += "".join(first_marks)
            if j == len(evs) - 1 and last_marks:
                t += "".join(last_marks)
            if ev.tuplet != tuplet_open:
                if tuplet_open:
                    toks.append("}")
                if ev.tuplet:
                    a, b = (int(x) for x in ev.tuplet.split("/"))
                    unscaled = ev.dur * Fraction(a, b)
                    span = dur_to_text(unscaled * b) or ""
                    toks.append(f"\\tuplet {ev.tuplet} {span} {{".replace("  ", " "))
                tuplet_open = ev.tuplet
            toks.append(t if phone is None else f"\n{t} %@{i},{j}\n")
        if tuplet_open:
            toks.append("}")
        if not evs:
            rest = f"R{dur_to_text(sig) or '1'}"
            toks.append(rest if phone is None else f"\n{rest} %@{i},0\n")

        line = " ".join(pre + toks) + " |"
        post: list[str] = []
        if restore_len:
            post.append(f"\\set Timing.measureLength = {_moment(sig)}")
        if meas.get("bar"):
            post.append(f'\\bar {lq(meas["bar"])}')
        if jump_at == i:
            if not meas.get("bar"):
                post.append('\\bar "||"')
            post.append("\\once \\override Score.RehearsalMark.self-alignment-X = #RIGHT "
                        "\\once \\override Score.RehearsalMark.break-visibility = ##(#t #t #f) "
                        f"\\mark \\markup \\italic {lq(jump_text)}")
        if i == n_meas - 1 and not meas.get("bar") and jump_at != i:
            post.append('\\bar "|."')
        post += after[i]
        body.append(f"  % t. {measure_label(meas.get('n'))}\n  {line}" + (" " + " ".join(post) if post else ""))
        if lily_bar is not None:
            lily_bar += 1
        if partial:
            lily_bar = None

    # --- tekst
    slots = all_lyric_slots(piece)
    verse1 = [ctxs[mi].events[ej].syl for mi, ej in slots]
    verses: list[tuple[str | None, list]] = []
    extra = piece.get("lyrics_extra_verses") or []
    if any(s for s in verse1):
        verses.append((piece.get("verse1_label") or ("1." if extra else None), verse1))
    for v in extra:
        if not v:
            continue
        label, syls = (v[0], v[1:]) if isinstance(v[0], str) and re.fullmatch(r"\d+\.?", v[0].strip()) else (None, v)
        if len(syls) > len(slots):
            warnings.append(f"Zwrotka {label or ''}: więcej sylab ({len(syls)}) niż nut ({len(slots)}).")
        verses.append((label, list(syls)))

    lyr_blocks = []
    for label, syls in verses:
        st = f"\\set stanza = {lq(label)} " if label else ""
        lyr_blocks.append(f"  \\new Lyrics \\lyricsto \"glos\" {{\n    {st}{build_lyrics(syls)}\n  }}")

    if bar_mode == "every":
        barnum = ("barNumberVisibility = #all-bar-numbers-visible\n      "
                  "\\override BarNumber.break-visibility = ##(#f #t #t)")
    elif isinstance(bar_mode, int) or (isinstance(bar_mode, str) and bar_mode.isdigit()):
        barnum = (f"barNumberVisibility = #(every-nth-bar-number-visible {int(bar_mode)})\n      "
                  "\\override BarNumber.break-visibility = ##(#f #t #t)")
    else:
        barnum = ""

    head = {
        "title": piece.get("title") or "",
        "subtitle": piece.get("subtitle") or "",
        "composer": piece.get("composer") or "",
        "poet": piece.get("poet") or "",
        "instrument": tr(VOICE_NAMES_PL.get(voice, voice)),
    }
    header = "\n".join(f"  {k} = {lq(v)}" for k, v in head.items() if v)
    if phone is not None:                                   # na wąskiej kartce: tytuł w wierszach, bez autorów
        rows = " ".join(lq(r) for r in textwrap.wrap(head["title"], 24)) or '""'
        rows += " \\vspace #0.7" if " \"" in rows else ""
        header = f"  title = \\markup \\fontsize #-1 \\center-column {{ {rows} }}\n  subtitle = {lq(phone)}"
    music = "\n".join(body)
    lyrics = "\n".join(lyr_blocks)
    ly = f"""\\version "2.26.0"
% {APP_NAME}
\\header {{
{header}
  tagline = ##f
}}
\\paper {{
{PAPER if phone is None else PHONE_PAPER}
}}
glosMusic = {{
  \\clef {lq(clef)}
  \\dynamicUp
  \\set melismaBusyProperties = #'(melismaBusy tieMelismaBusy completionBusy)
{music}
}}
\\score {{
  <<
  \\new Staff {'\\with { \\consists "Ambitus_engraver" } ' if phone is None else ''}{{
    \\new Voice = "glos" {{ \\glosMusic }}
  }}
{lyrics}
  >>
  \\layout {{
    \\context {{ \\Score
      {barnum}
      \\override BarNumber.font-size = #-2
    }}
    \\context {{ \\Lyrics \\override LyricText.font-size = #0.5 }}
  }}
}}
"""
    return ly


def compile_pdf(ly_text: str, out_pdf: Path, png: bool = False, keep_ly: bool = True, links: bool = False) -> dict:
    """Składa PDF. links: zostaw w PDF odnośniki nut do wierszy pliku .ly (położenie nut dla filmu na telefon). Zwraca {'ok', 'warnings', 'errors', 'log', 'pdf', 'png'}."""
    out_pdf = Path(out_pdf)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="altx_ly_"))
    try:
        src = work / "score.ly"
        src.write_text(ly_text, encoding="utf-8")
        args = [tool("lilypond"), *([] if links else ["-dno-point-and-click"]), "-dcrop=#f", "--pdf"]
        if png:
            args += ["--png", "-dresolution=110"]
        args += ["-o", work / "score", src]
        cp = run_tool(args, timeout=300, cwd=work)
        log = cp.stderr_text + cp.stdout_text
        warnings = [ln.strip() for ln in log.splitlines() if "warning:" in ln.lower() or "ostrzeżenie" in ln.lower()]
        errors = [ln.strip() for ln in log.splitlines() if "error:" in ln.lower() or "błąd" in ln.lower()]
        res = {"ok": cp.returncode == 0 and (work / "score.pdf").exists(), "warnings": warnings, "errors": errors,
               "log": log, "pdf": None, "png": []}
        if (work / "score.pdf").exists():
            shutil.copyfile(work / "score.pdf", out_pdf)
            res["pdf"] = out_pdf
        if keep_ly:
            out_pdf.with_suffix(".ly").write_text(ly_text, encoding="utf-8")
        for k, p in enumerate(sorted(work.glob("score*.png"))):
            dst = out_pdf.with_name(f"{out_pdf.stem}_p{k + 1}.png")
            shutil.copyfile(p, dst)
            res["png"].append(dst)
        return res
    finally:
        shutil.rmtree(work, ignore_errors=True)
