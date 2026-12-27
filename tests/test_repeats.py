"""Powtórki i volty wykrywane na obrazie – na własnych nutach złożonych w LilyPond (bez cudzych materiałów)."""
import cv2
import numpy as np
import pytest

from altextractor.omr.preprocess import imread
from altextractor.omr.repeats import check_open_repeats, find_marks
from altextractor.omr.staves import analyze_page
from altextractor.render.audio import run_tool
from altextractor.core.paths import tool

UP = "c''4. d''8 e''4 f''4 | g''2 e''2 | "
LOW = "c'4. d'8 e'4 f'4 | g'2 e'2 | "


def ly(rep: bool) -> str:
    def music(x):
        a, b = x, x.replace("4.", "2").replace("8 ", "4 ").replace("2 d", "2 d", 1)
        b = x                                   # ten sam materiał w voltach
        if not rep:
            return a + b + a + b
        return a + "\\repeat volta 2 { " + a + "} \\alternative { { " + b + "} { " + b + "} } "
    return ("\\version \"2.26.0\" \\paper { indent = 0 tagline = ##f system-count = 2 } \\new ChoirStaff << "
            "\\new Staff << \\new Voice { \\voiceOne " + music(UP) + "} \\new Voice { \\voiceTwo " + music(LOW) + "} >> "
            "\\new Staff { \\clef bass " + music(LOW.replace("'", "")) + "} >>")


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    d = tmp_path_factory.mktemp("powt")
    out = {}
    for rep in (True, False):
        src = d / f"r{int(rep)}.ly"
        src.write_text(ly(rep), encoding="utf-8")
        run_tool([tool("lilypond"), "--png", "-dresolution=250", "-o", d / src.stem, src], timeout=120, cwd=d)
        out[rep] = imread(next(d.glob(f"{src.stem}*.png")), cv2.IMREAD_GRAYSCALE)
    return out


def bent(img: np.ndarray, px: float) -> np.ndarray:
    """Kartka wygięta jak na zdjęciu: lewy brzeg opada o px pikseli."""
    h, w = img.shape
    x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(img, x, y - px * np.clip(1 - x / (0.3 * w), 0, 1) ** 2, cv2.INTER_LINEAR, borderValue=255)


@pytest.mark.parametrize("px", [0, 14])
def test_repeat_signs_and_voltas_are_found(pages, px):
    marks = find_marks(bent(pages[True], px))
    kinds = [m.kind for m in marks]
    assert kinds.count("start") == 1 and kinds.count("end") == 1, marks
    end = next(m for m in marks if m.kind == "end")
    assert end.volta and end.volta[0] < end.x < end.volta[1]


def test_page_with_two_systems_is_analysed(pages):
    assert [len(s.staves) for s in analyze_page(pages[True])] == [2, 2]


def test_dotted_notes_are_not_repeats(pages):
    assert [len(s.staves) for s in analyze_page(pages[False])] == [2, 2]
    assert find_marks(pages[False]) == []


def test_open_repeat_is_kept_and_flagged():
    p = {"voice": "A", "form": {"repeats": [{"start": 2, "end": None}]},
         "measures": [{"n": k, "events": [{"lily": "c'1"}]} for k in (1, 2, 3)]}
    assert len(check_open_repeats(p)) == 1
    assert p["form"]["repeats"] == [{"start": 2, "end": None}] and "nie widać jej końca" in p["measures"][1]["flags"][0]
