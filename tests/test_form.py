import sys
from pathlib import Path

from altextractor.core.form_expand import expand
from altextractor.core.model import load_piece

from tests._dane import REF, needs_private

sys.path.insert(0, str(REF))


def _numbers(piece, order):
    return [piece["measures"][i]["n"] for i in order]


@needs_private
def test_nocnej_order_matches_reference():
    import pieces
    p = load_piece(REF / "nocnej" / "reference.json")
    order, warnings = expand(p)
    assert _numbers(p, order) == pieces.NOCNEJ["order"]
    assert warnings == []


@needs_private
def test_linear_pieces():
    import hodie_data
    import pieces
    p = load_piece(REF / "bracia" / "reference.json")
    assert _numbers(p, expand(p)[0]) == pieces.BRACIA["order"]
    h = load_piece(REF / "hodie" / "reference.json")
    assert _numbers(h, expand(h)[0]) == hodie_data.ORDER


def _mini(form, n=6):
    return {"measures": [{"n": i + 1, "events": [{"lily": "c'1"}]} for i in range(n)], "form": form}


def test_voltas():
    p = _mini({"repeats": [{"start": 1, "end": 6, "endings": [[4, 4], [5, 6]]}]})
    assert _numbers(p, expand(p)[0]) == [1, 2, 3, 4, 1, 2, 3, 5, 6]


def test_ds_without_fine_warns():
    p = _mini({"segno": 2, "ds_al_fine_at": 6})
    order, w = expand(p)
    assert _numbers(p, order) == [1, 2, 3, 4, 5, 6, 2, 3, 4, 5, 6]
    assert any("Fine" in x for x in w)


def test_repeat_without_end_warns():
    p = _mini({"repeats": [[3, None]]})
    order, w = expand(p)
    assert any("znaku końca" in x for x in w)


def test_dc_al_coda():
    p = _mini({"dc_al_coda_at": 4, "to_coda": 2, "coda": 5})
    assert _numbers(p, expand(p)[0]) == [1, 2, 3, 4, 1, 2, 5, 6]
