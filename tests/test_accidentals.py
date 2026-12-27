"""Znaki chromatyczne, których nie ma na zdjęciu (rysunek nut wykonany w teście)."""
import cv2
import numpy as np
import pytest

from altextractor.omr.accidentals import drop_invented

SP, X0, TOPS = 20, 120, (300, 560)
STEPS = "CDEFGAB"


def note_y(step: str, octave: int) -> int:
    return int(TOPS[0] + (5 * 7 + 3 - (octave * 7 + STEPS.index(step))) / 2 * SP)


def picture(notes: list[tuple[int, str, int, str]]) -> np.ndarray:
    """notes: (x, stopień, oktawa, narysowany znak)"""
    im = np.full((900, 1700), 255, np.uint8)
    for top in TOPS:
        for k in range(5):
            cv2.line(im, (X0, top + k * SP), (1600, top + k * SP), 0, 2)
    for x in (X0, 1600):
        cv2.line(im, (x, TOPS[0]), (x, TOPS[1] + 4 * SP), 0, 3)
    for x, step, octave, sign in notes:
        y = note_y(step, octave)
        cv2.ellipse(im, (x, y), (13, 9), -20, 0, 360, 0, -1)
        cv2.line(im, (x + 12, y), (x + 12, y - 70), 0, 2)
        a = x - 34
        if sign == "sharp":
            for dx in (-5, 5):
                cv2.line(im, (a + dx, y - 27), (a + dx, y + 27), 0, 2)
            for dy in (-9, 9):
                cv2.line(im, (a - 10, y + dy + 3), (a + 10, y + dy - 3), 0, 5)
        elif sign == "flat":
            cv2.line(im, (a - 6, y - 40), (a - 6, y + 10), 0, 2)
            cv2.ellipse(im, (a, y + 1), (8, 9), 0, 0, 360, 0, 3)
    return im


def xml(notes, fifths=0) -> str:
    """notes: (x, stopień, oktawa, alter, znak wg silnika)"""
    out = [f'<score-partwise><part id="P1"><measure number="1"><attributes><key><fifths>{fifths}</fifths></key>'
           '<clef number="1"><sign>G</sign><line>2</line></clef></attributes>']
    for x, step, octave, alter, sign in notes:
        al = f"<alter>{alter}</alter>" if alter else ""
        ac = f"<accidental>{sign}</accidental>" if sign else ""
        out.append(f"<note><pitch><step>{step}</step>{al}<octave>{octave}</octave></pitch><duration>1</duration>"
                   f"<type>quarter</type>{ac}<staff>1</staff><!-- imgpos: {x}, {note_y(step, octave)} --></note>")
    return "".join(out) + "</measure></part></score-partwise>"


def alters(text: str) -> list[int]:
    import re
    return [int(m.group(1)) if (m := re.search(r"<alter>(-?\d)", n)) else 0 for n in re.findall(r"<note>.*?</note>", text)]


@pytest.mark.parametrize("sign,alter", [("sharp", 1), ("flat", -1)])
def test_printed_sign_stays(tmp_path, sign, alter):
    f = tmp_path / "a.musicxml"
    f.write_text(xml([(500, "A", 4, alter, sign), (800, "A", 4, alter, "")]), encoding="utf-8")
    text, ch = drop_invented(f, picture([(500, "A", 4, sign), (800, "A", 4, "")]))
    assert ch == [] and alters(text) == [alter, alter]


def test_invented_sign_is_dropped_for_the_whole_measure(tmp_path):
    f = tmp_path / "a.musicxml"
    f.write_text(xml([(500, "F", 4, 1, "sharp"), (800, "F", 4, 1, ""), (1100, "G", 4, 0, "")]), encoding="utf-8")
    text, ch = drop_invented(f, picture([(500, "F", 4, ""), (800, "F", 4, ""), (1100, "G", 4, "")]))
    assert len(ch) == 1 and ch[0]["changed"] and alters(text) == [0, 0, 0]


def test_invented_natural_is_only_flagged(tmp_path):
    f = tmp_path / "a.musicxml"
    f.write_text(xml([(500, "F", 4, 0, "natural")], fifths=1), encoding="utf-8")
    text, ch = drop_invented(f, picture([(500, "F", 4, "")]))
    assert len(ch) == 1 and not ch[0]["changed"] and alters(text) == [0]
