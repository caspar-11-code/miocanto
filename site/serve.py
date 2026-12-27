"""Podgląd strony na tym komputerze: http://127.0.0.1:8765 (obsługuje Range, więc przewijanie nagrań działa jak w sieci).

  python site\\serve.py [folder] [port]

Bez folderu pokazuje site/dist. Z folderem strony głównej (gamestheory-hub) stosuje jej plik _headers, więc zasady
bezpieczeństwa są takie jak po publikacji.
"""
from __future__ import annotations

import re
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def rules(root: Path) -> list[tuple[re.Pattern, dict[str, str | None]]]:
    """Plik _headers w zapisie Cloudflare Pages: ścieżka, pod nią nagłówki; „! Nazwa” kasuje wcześniejszy."""
    out: list = []
    for line in (root / "_headers").read_text(encoding="utf-8").splitlines() if (root / "_headers").is_file() else []:
        if line.startswith("/"):
            out.append((re.compile(".*".join(map(re.escape, line.strip().split("*"))) + "$"), {}))
        elif line.startswith("https:"):
            out.append((re.compile("$^"), {}))
        elif line.startswith("  ") and line.strip().startswith("!"):
            out[-1][1].setdefault(line.strip()[1:].strip(), None)
        elif line.startswith("  "):
            name, value = line.strip().split(":", 1)
            out[-1][1][name] = value.strip()
    return out


class Handler(SimpleHTTPRequestHandler):
    rules: list = []
    protocol_version = "HTTP/1.1"     # połączenie zostaje otwarte: zamykane od razu gubiło w Windows końcówki plików

    def translate_path(self, path):
        p = super().translate_path(path)
        return p + ".html" if not Path(p).exists() and Path(p + ".html").is_file() else p    # /about jak w Cloudflare

    def end_headers(self):
        found: dict = {}
        for pattern, headers in self.rules:
            if pattern.match(self.path.split("?")[0]):
                found.update(headers)
        for name, value in found.items():
            if value and name != "Strict-Transport-Security":
                self.send_header(name, value)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        p = Path(self.translate_path(self.path))
        if not m or not p.is_file():
            return super().do_GET()
        data = p.read_bytes()
        a, b = int(m[1]), min(int(m[2] or len(data) - 1), len(data) - 1)
        if a > b:
            return self.send_error(416)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(str(p)))
        self.send_header("Content-Range", f"bytes {a}-{b}/{len(data)}")
        self.send_header("Content-Length", str(b - a + 1))
        self.end_headers()
        self.wfile.write(data[a:b + 1])


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "dist"
    Handler.rules = rules(root)
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[2]) if len(sys.argv) > 2 else 8765), partial(Handler, directory=str(root))).serve_forever()
