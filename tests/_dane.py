"""Utwory do testów. `tests/reference` to nuty objęte prawami autorskimi: są tylko na komputerze autora, nie ma ich
w repozytorium. `tests/public` to własne opracowanie „Cichej nocy” (melodia: F. X. Gruber, 1818) – dostępne zawsze.

ALTEXTRACTOR_PUBLIC_TESTS=1 uruchamia testy tak, jak zobaczy je ktoś, kto pobrał kod z repozytorium."""
import os
from pathlib import Path

import pytest

REF = Path(__file__).resolve().parent / "reference"
PUBLIC = REF.with_name("public")
PRIVATE = (REF / "bracia" / "reference.json").exists() and not os.environ.get("ALTEXTRACTOR_PUBLIC_TESTS")
SONG = REF / "bracia" if PRIVATE else PUBLIC          # utwór do testów okna: page1.jpg + reference.json
needs_private = pytest.mark.skipif(not PRIVATE, reason="nuty objęte prawami autorskimi, tylko lokalnie")
