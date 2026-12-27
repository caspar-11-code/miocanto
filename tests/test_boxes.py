"""Ramki taktów z położenia nut i krótkie unisono na końcu utworu."""
from altextractor.core.validate import autocorrect_octaves
from altextractor.omr.boxes import boxes_from_positions, merged_rows, spread_rows
from altextractor.omr.staves import Staff, System


def system(y, x0=100, x1=1000, bars=()):
    st = [Staff([y + 20 * k for k in range(5)], x0, x1), Staff([y + 250 + 20 * k for k in range(5)], x0, x1)]
    return System(st, list(bars), x0, x1)


def test_one_box_per_measure_despite_false_barlines():
    sy = [system(100, bars=[200, 395, 520, 690]), system(800, bars=[610])]        # 200 i 520 to laseczki
    pos = [[(150, 350, 140), (450, 640, 150), (740, 950, 140), (150, 560, 840), (660, 900, 830)],
           [(150, 360, 390), (440, 650, 390), (740, 940, 400), (160, 550, 1090), (650, 910, 1090)]]
    b = boxes_from_positions(pos, sy)
    assert [(x[0], x[2]) for x in b] == [(100, 395), (395, 690), (690, 1000), (100, 610), (610, 1000)]
    assert b[0][1] < 100 and b[0][3] > 430 and b[3][1] > b[0][3] - 60


def test_measures_without_positions_get_a_place():
    b = boxes_from_positions([[(150, 300, 140), None, (700, 900, 140), None]], [system(100)])
    assert len(b) == 4 and all(p[2] == q[0] and p[2] > p[0] for p, q in zip(b, b[1:]))


def test_mixed_order_gives_no_boxes():
    assert boxes_from_positions([[(600, 800, 140), (150, 300, 140)]], [system(100)]) == []
    assert boxes_from_positions([[None, None]], [system(100)]) == []


def piece():
    ms = [{"n": k + 1, "events": [{"lily": "f\'4"}, {"lily": "a\'4"}, {"lily": "c\'\'2"}]} for k in range(5)]
    ms.append({"n": 6, "events": [{"lily": "bes1"}]})
    ms[0]["time"] = "4/4"
    return {"title": "x", "voice": "S", "measures": ms, "form": {}}


def test_short_unison_is_not_shifted():
    p = piece()
    assert autocorrect_octaves(p, "S", {5}) == [] and p["measures"][5]["events"][0]["lily"] == "bes1"
    p = piece()
    assert autocorrect_octaves(p, "S", set()) == [5] and p["measures"][5]["events"][0]["lily"] == "bes\'1"


def test_rhythm_message_uses_the_time_signature():
    from altextractor.core.validate import validate_piece
    p = {"title": "x", "voice": "A", "form": {}, "measures": [
        {"n": 1, "time": "6/8", "events": [{"lily": "d'2."}]}, {"n": 2, "events": [{"lily": "d'4"}, {"lily": "d'4."}]},
        {"n": 3, "events": [{"lily": "d'2."}]}]}
    validate_piece(p)
    assert p["measures"][1]["flags"] == ["suma wartości w takcie 5/8 zamiast 6/8"]


def test_merged_rows_are_detected():
    sy = [system(100), system(480), system(860)]
    good = [[(150, 300, 140), (400, 600, 140), (150, 300, 520), (150, 300, 900)],
            [(150, 300, 390), (400, 600, 390), (150, 300, 770), (150, 300, 1150)]]
    assert merged_rows(good, sy) == []
    glued = [[(150, 300, 140), (400, 600, 140), (150, 300, 520)], [(150, 300, 390), (400, 600, 390), (150, 300, 1150)]]
    assert merged_rows(glued, sy) == [1]


def test_spread_rows_moves_rows_apart(tmp_path, monkeypatch):
    import cv2
    import numpy as np
    from altextractor.omr import boxes
    sy = [system(100), system(480), system(860)]
    img = np.full((1300, 1100), 250, np.uint8)
    for s in sy:
        for st in s.staves:
            for y in st.lines_y:
                cv2.line(img, (100, int(y)), (1000, int(y)), 0, 2)
    cv2.line(img, (300, 420), (300, 455), 0, 3)           # laseczka wystająca w stronę następnego rzędu
    src, dst = tmp_path / "a.png", tmp_path / "b.png"
    cv2.imwrite(str(src), img)
    monkeypatch.setattr(boxes, "analyze_page", lambda gray: sy)
    assert spread_rows(src, dst)
    out = cv2.imread(str(dst), 0)
    assert out.shape == (1300 + 2 * 9 * 20, 1100)
    assert (out < 100).sum() == (img < 100).sum()          # nic nie zniknęło
    assert (out[420:456, 300] < 100).all() and (out[465:640] == 250).all()     # cięcie pod laseczką
    monkeypatch.setattr(boxes, "analyze_page", lambda gray: sy[:1])
    assert not spread_rows(src, dst)


def test_stems_are_not_bar_lines_and_wrong_numbers_are_not_drawn(tmp_path):
    """„Cicha noc”: laseczki sopranu i altu razem są tak wysokie jak kreska, a taktów jest 12, po 4 w systemie."""
    import json
    from pathlib import Path
    from types import SimpleNamespace

    from altextractor.hybrid.overlay import build_images
    from altextractor.hybrid.prompt_builder import build_prompt
    from altextractor.omr.pipeline import prepare_images
    photo = Path(__file__).parent / "public" / "page1.jpg"
    prepare_images([photo], tmp_path / "obrazy", True, None)
    proj = SimpleNamespace(work=tmp_path, input_dir=tmp_path, omr_piece_path=tmp_path / "piece_odczyt.json")
    ims = build_images(proj, tmp_path / "a")
    assert (ims[0].first_measure, ims[-1].last_measure) == (1, 12)
    assert "na czerwono" in build_prompt("x", "A", 1, ims)
    # program przeczytał inną liczbę taktów niż widać kresek: lepiej bez numerów niż z błędnymi
    proj.omr_piece_path.write_text(json.dumps({"measures": [{"n": i, "page": 1} for i in range(1, 12)]}), encoding="utf-8")
    ims = build_images(proj, tmp_path / "b")
    assert all(im.first_measure is None for im in ims)
    assert "na czerwono" not in build_prompt("x", "A", 1, ims) and "licz od 1" in build_prompt("x", "A", 1, ims)
