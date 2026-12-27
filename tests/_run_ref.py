import sys, json, time
from altextractor.core.model import load_piece
from altextractor.core.form_expand import expand
from altextractor.core.paths import default_settings
from altextractor.render.generate import generate_outputs
s = default_settings()
for name in sys.argv[1:]:
    p = load_piece(f"tests/reference/{name}/reference.json")
    order, w = expand(p)
    t = time.time()
    rep = generate_outputs(p, f"tests/_out/{name}", s, musicxml=False)
    print(name, "ok" if rep["ok"] else "FAIL", f"{time.time()-t:.1f}s")
    for c in rep["checks"]: print("  ", c)
    for x in rep["warnings"]: print("  W:", x)
    for x in rep["lilypond"]["warnings"][:10]: print("  LY:", x)
    for x in rep["lilypond"]["errors"][:10]: print("  LYERR:", x)
