"""Tryb hybrydowy: wczytanie odpowiedzi czatu, kontrola sum, prompt poprawkowy, scalanie poprawek."""
import json
from pathlib import Path

import pytest

from altextractor.hybrid.json_import import (JSONImportError, check, extract_json, finalize, merge_fix, normalize)
from altextractor.hybrid.prompt_builder import build_prompt, continue_prompt, correction_prompt

ROOT = Path(__file__).resolve().parent.parent

GOOD = {"title": "Test", "voice": "A", "clef": "treble", "measures": [
    {"n": 1, "key": "f major", "time": "3/4", "events": [{"lily": "f'2", "syl": "No-"}, {"lily": "e'4", "syl": "cnej"}]},
    {"n": 2, "events": ["f'2", "g'4"], "confidence": "low", "note": "rozmazane"},
    {"n": 3, "events": [{"lily": "a'2."}]},
]}


def test_extract_from_chat_text():
    txt = "Oto odczyt:\n```json\n" + json.dumps(GOOD, ensure_ascii=False, indent=1) + "\n```\nDaj znać, jeśli…"
    assert extract_json(txt)["measures"][0]["n"] == 1
    # przecinki na końcu, cudzysłowy z edytora
    assert extract_json('{"measures": [{"n": 1, "events": [{"lily": "c\'4"},],},]}')["measures"][0]["n"] == 1
    with pytest.raises(JSONImportError, match="ucięta"):
        extract_json('```json\n{"measures": [{"n": 1, "events": [\n```')
    with pytest.raises(JSONImportError):
        extract_json("Nie umiem odczytać tych nut.")


def test_check_rhythm_and_syntax():
    bad = json.loads(json.dumps(GOOD))
    bad["measures"][1]["events"] = ["f'2", "g'"]       # wartość dziedziczona: 2 + 2 = za dużo
    bad["measures"][2]["events"] = [{"lily": "x'4"}]  # zły zapis
    bad["measures"].append({"n": 6, "events": [{"lily": "R2."}]})
    p = normalize(bad)
    probs = check(p)
    texts = " | ".join(f"{x.n}:{x.text}" for x in probs)
    assert "2:suma wartości 4/4 zamiast 3/4" in texts
    assert "3:nieczytelny zapis „x'4”" in texts
    assert "brak taktów o numerach: 4–5" in texts
    cp = correction_prompt(probs, "Test")
    assert "takt 2" in cp and "takt 3" in cp and "TYLKO" in cp
    assert not check(normalize(GOOD))


def test_merge_fix_and_finalize():
    p = normalize(GOOD)
    p["measures"][1]["events"] = [{"lily": "f'2"}, {"lily": "g'2"}]
    assert check(p)
    merge_fix(p, extract_json('{"measures": [{"n": 2, "events": [{"lily": "f\'2", "syl": "chwi-"}, {"lily": "g\'4"}]}]}'))
    assert not check(p)
    assert p["measures"][0]["key"] == "f major"
    piece, _ = finalize(p, "Nocnej chwili", "A")
    assert piece["title"] == "Nocnej chwili"
    assert piece["measures"][0]["confidence"] == "high"


def test_finalize_keeps_claude_uncertainty():
    piece, _ = finalize(normalize(GOOD), "T", "A")
    m2 = piece["measures"][1]
    assert m2["confidence"] == "low" and any("rozmazane" in f for f in m2["flags"])


def test_reference_json_roundtrip():
    """Gotowy utwór w formacie programu przechodzi kontrolę bez błędów."""
    from tests._dane import SONG
    data = json.loads((SONG / "reference.json").read_text(encoding="utf-8"))
    assert not [x for x in check(normalize(data)) if x.hard]


def test_api_loop_with_fake_client(monkeypatch, tmp_path):
    """Wariant API bez sieci: 1. odpowiedź ma zły takt → automatyczny prompt poprawkowy → poprawka scalona."""
    from types import SimpleNamespace
    import anthropic
    import numpy as np
    from altextractor.hybrid import api_client
    from altextractor.hybrid.overlay import ClaudeImage
    from altextractor.omr.preprocess import imwrite

    bad = json.loads(json.dumps(GOOD))
    bad["measures"][1]["events"] = [{"lily": "f'2"}]          # takt 2 (środkowy) za krótki
    replies = [json.dumps(bad), '```json\n{"measures": [{"n": 2, "events": [{"lily": "f\'2"}, {"lily": "g\'4"}]}]}\n```']
    calls = []

    def msg(text):
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=500,
                                                     cache_creation_input_tokens=5000, cache_read_input_tokens=0))

    class Stream:
        def __init__(self, m):
            self.m = m

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def __iter__(self):
            return iter(())

        def get_final_message(self):
            return self.m

    class Client:
        def __init__(self, **kw):
            assert kw["api_key"] == "sk-ant-test"
            self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

        def stream(self, **kw):
            calls.append(kw)
            return Stream(msg(replies[len(calls) - 1]))

    monkeypatch.setattr(api_client, "get_key", lambda: "sk-ant-test")
    monkeypatch.setattr(anthropic, "Anthropic", Client)
    img = imwrite(tmp_path / "claude_s01_1.png", np.full((300, 400, 3), 255, np.uint8))
    ims = [ClaudeImage(img, 1, 1, 1, 3, 1, 400, 300)]
    res = api_client.read_with_claude(ims, "PROMPT", {"claude_fix_rounds": 2}, title="Test")
    assert res.rounds == 2 and not res.problems
    assert [e["lily"] for e in res.piece["measures"][1]["events"]] == ["f'2", "g'4"]
    assert calls[0]["model"] == "claude-opus-5-6" and calls[0]["fallbacks"] == "default"
    assert calls[0]["thinking"] == {"type": "adaptive"} and calls[0]["output_config"]["effort"] == "high"
    second_user = calls[1]["messages"][2]["content"]      # [prompt+obrazy, odpowiedź 1, prompt poprawkowy, …]
    assert "takt 2" in second_user and "TYLKO" in second_user
    assert calls[0]["messages"][0]["content"][1]["source"]["media_type"] == "image/jpeg"
    assert res.usd > 0
    est = api_client.estimate(ims, "PROMPT", "claude-opus-5-6", 3)
    assert 0 < est.usd_low < est.usd_high and "USD" in est.text()


def test_prompt_contents():
    t = build_prompt("Nocnej chwili", "A", 1)
    assert '"Nocnej chwili"' in t and "głos ALT" in t and "laseczki w dół" in t
    assert '"measures"' in t and "lyrics_extra_verses" in t
    t2 = build_prompt("X", "T", 2, template="Odczytaj <GŁOS> z <TYTUŁ>.")
    assert t2.startswith("Odczytaj TENOR z X.")


def test_model_saved_by_older_version():
    from altextractor.hybrid.api_client import DEFAULT_MODEL, MODELS, current_model
    assert current_model("claude-opus-5-5") == DEFAULT_MODEL == current_model(None) == current_model("inny")
    assert current_model("claude-sonnet-5-5").startswith("claude-sonnet") and current_model("claude-sonnet-5-5") in MODELS


SHORT = """Jasne, oto odczyt:
```json
{"title": "Test", "voice": "A", "clef": "treble", "measures": [
 {"n": 1, "key": "f major", "time": "3/4", "events": "f'4 <c' f'>4 r4", "syl": "No- cnej", "cues": "g'4 a'2"},
 {"n": 2, "events": "f'2~ f'4!", "syl": "chwi- _", "confidence": "low", "note": "rozmazane"},
 {"n": 3, "events": ["a'4", {"lily": "a'8", "tuplet": "3/2"}, {"lily": "b'8", "tuplet": "3/2"}, {"lily": "a'8", "tuplet": "3/2"}, "g'4"]}
]}
```"""


def test_short_notation():
    p = normalize(extract_json(SHORT))
    assert not check(p)
    m1, m2, m3 = p["measures"]
    assert [e["lily"] for e in m1["events"]] == ["f'4", "<c' f'>4", "r4"] and len(m1["cues"]) == 2
    assert [e.get("syl") for e in m1["events"]] == ["No-", "cnej", None] and m1["confidence"] == "high"
    assert m2["events"][1] == {"lily": "f'4", "fermata": True, "syl": "_"}
    assert m3["events"][1]["tuplet"] == "3/2"
    # inna liczba sylab niż nut: takt zostaje, ale do sprawdzenia
    odd = normalize({"measures": [{"n": 1, "time": "3/4", "events": "f'4 g'4 a'4", "syl": "No- cnej"}]})["measures"][0]
    assert odd["confidence"] == "medium" and "sylab" in odd["note"]


def test_answer_cut_in_the_middle_and_continued():
    bars = [f'{{"n": {n}, "events": "f\'4 g\'4 a\'4 g\'4"}}' for n in range(1, 9)]
    whole = '```json\n{"title": "T", "measures": [\n' + ",\n".join(bars)
    cut = extract_json(whole[:whole.index('"n": 6') + 25])
    assert cut["_cut"] and [m["n"] for m in cut["measures"]] == [1, 2, 3, 4, 5]
    assert "od taktu 6" in continue_prompt(5)
    # cała rozmowa wklejona naraz: urwany blok, dalszy ciąg i poprawka taktu 2
    rest = '```json\n{"measures": [' + ",".join(bars[5:]) + "]}\n```"
    fix = '```json\n{"measures": [{"n": 2, "events": "a\'1"}]}\n```'
    talk = whole[:whole.index('"n": 6') + 25] + "\n```\nDalej:\n" + rest + "\nPoprawka:\n" + fix
    p = normalize(extract_json(talk))
    assert [m["n"] for m in p["measures"]] == list(range(1, 9)) and p["measures"][1]["events"] == [{"lily": "a'1"}]
    assert not p.get("_cut") and not check(p)


def test_image_limits_of_assistants():
    from altextractor.hybrid.overlay import CLAUDE, OTHERS, fit_scale, image_tokens
    for lim in (CLAUDE, OTHERS):
        for w, h in ((3000, 4000), (4000, 900), (1200, 5000)):
            s = fit_scale(w, h, lim)
            assert max(w, h) * s <= lim.edge + 1 and image_tokens(int(w * s), int(h * s), lim.field) <= lim.fields
