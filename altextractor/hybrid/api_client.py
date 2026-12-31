"""Tryb hybrydowy – wariant API (spec p. 4b): obrazy + prompt do Claude, odbiór JSON, automatyczne poprawki.

- Klucz API: tylko Menedżer poświadczeń Windows (keyring), nigdy w pliku.
- Koszt szacowany LOKALNIE (bez wysyłania czegokolwiek) i pokazywany przed wysłaniem.
- Nic nie jest wysyłane bez kliknięcia użytkownika (wywołuje to wyłącznie okno trybu Claude).
"""
from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field
from typing import Callable

import cv2

from ..appinfo import APP_NAME, LEGACY_NAME
from ..core.i18n import dec, tr
from ..omr.preprocess import imread
from .json_import import JSONImportError, Problem, check, extract_json, merge_fix, normalize
from .prompt_builder import correction_prompt, only_json

KEYRING_SERVICE = APP_NAME
KEYRING_USER = "anthropic_api_key"

# cennik Anthropic (USD za 1 mln tokenów: wejście, wyjście), stan 2026-12-26 – aktualne ceny: anthropic.com/pricing
MODELS = {
    "claude-opus-5-6": ("Claude Opus 5.6 – trudne kartki i rękopisy (zalecany)", 4.0, 20.0),
    "claude-sonnet-5-6": ("Claude Sonnet 5.6 – wyraźny druk, o połowę tańszy", 2.0, 10.0),
}
MODEL_HINTS = {                                 # zdanie pod listą: do czego który wybrać
    "claude-opus-5-6": "Wybierz go, gdy nuty są pisane ręcznie, kserówka jest słaba albo na stronie jest dużo głosów. "
                       "Kosztuje dwa razy tyle co Sonnet.",
    "claude-sonnet-5-6": "Wystarczy, gdy druk jest wyraźny, a utwór prosty. Zaznaczone takty sprawdź uważniej.",
}
DEFAULT_MODEL = "claude-opus-5-6"
CACHE_READ = 0.05                               # odczyt z pamięci podręcznej: część ceny wejścia
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ApiError(RuntimeError):
    pass


def current_model(saved: str | None) -> str:
    """Model z ustawień; zapisany w starszej wersji programu → obecny z tej samej rodziny."""
    if saved in MODELS:
        return saved
    family = (saved or "").split("-")[1:2]
    return next((m for m in MODELS if m.split("-")[1:2] == family), DEFAULT_MODEL)


# ------------------------------------------------------------------ klucz
def get_key() -> str | None:
    try:
        import keyring
        return next((k for s in dict.fromkeys((KEYRING_SERVICE, LEGACY_NAME))
                     if (k := keyring.get_password(s, KEYRING_USER))), None)
    except Exception:  # noqa: BLE001
        return None


def set_key(key: str) -> None:
    import keyring
    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key.strip())


def delete_key() -> None:
    import keyring
    for service in dict.fromkeys((KEYRING_SERVICE, LEGACY_NAME)):
        try:
            keyring.delete_password(service, KEYRING_USER)
        except keyring.errors.PasswordDeleteError:
            pass


def mask(key: str | None) -> str:
    return f"{key[:7]}…{key[-4:]}" if key and len(key) > 14 else (tr("zapisany") if key else tr("brak"))


# ------------------------------------------------------------------ koszt
@dataclass
class CostEstimate:
    model: str
    input_tokens: int
    output_low: int
    output_high: int
    usd_low: float
    usd_high: float

    @property
    def usd_mid(self) -> float:
        return (self.usd_low + self.usd_high) / 2

    def text(self) -> str:
        return tr("ok. {0} USD (od {1} do {2} USD)".format(*(dec(f"{x:.2f}") for x in (self.usd_mid, self.usd_low,
                                                                                       self.usd_high))))


def prices(model: str) -> tuple[float, float]:
    _, pin, pout = MODELS.get(model, MODELS[DEFAULT_MODEL])
    return pin, pout


def estimate(images: list, prompt: str, model: str, measures_hint: int | None = None) -> CostEstimate:
    """Szacunek lokalny: obrazy wg wzoru ceil(w/28)·ceil(h/28) tokenów, tekst ~3,2 znaku/token, odpowiedź
    ~70 tokenów JSON na takt (zapis skrócony) × 1,5–4 (rozważanie modelu); górna granica z jedną rundą poprawek."""
    pin, pout = prices(model)
    inp = sum(im.tokens for im in images) + int(len(prompt) / 3.2) + 40 * len(images) + 50
    meas = measures_hint or max(8, 12 * len(images))
    js = 70 * meas
    lo, hi = int(js * 1.5), int(js * 4)
    usd_lo = (inp * 1.25 * pin + lo * pout) / 1e6                       # zapis do pamięci podręcznej: ×1,25
    usd_hi = (inp * 1.25 * pin + hi * pout + (inp * CACHE_READ + js) * pin + 3000 * pout) / 1e6
    return CostEstimate(model, inp, lo, hi, usd_lo, usd_hi)


# ------------------------------------------------------------------ wysyłka
@dataclass
class ApiResult:
    piece: dict
    problems: list[Problem]
    rounds: int
    input_tokens: int = 0
    output_tokens: int = 0
    usd: float = 0.0
    model: str = ""
    texts: list[str] = field(default_factory=list)


def _image_block(path) -> dict:
    img = imread(path)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])   # JPEG: ~5× mniej danych niż PNG
    if not ok:
        raise ApiError(f"Nie udało się zakodować obrazu {path}")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.standard_b64encode(buf.tobytes()).decode("ascii")}}


def _call(client, model: str, effort: str, messages: list, progress, cancelled, label: str):
    t0 = time.time()
    chars = 0
    with client.beta.messages.stream(
        model=model,
        max_tokens=64000,
        messages=messages,
        thinking={"type": "adaptive"},
        output_config={"effort": effort},
        cache_control={"type": "ephemeral"},        # rundy poprawek czytają obrazy z pamięci podręcznej (×0,05)
        betas=[FALLBACK_BETA],
        fallbacks="default",                        # odmowa filtra bezpieczeństwa → ten sam odczyt innym modelem
    ) as stream:
        for event in stream:
            if cancelled and cancelled():
                stream.close()
                raise ApiError("Anulowano.")
            if getattr(event, "type", "") == "content_block_delta" and getattr(event.delta, "type", "") == "text_delta":
                chars += len(event.delta.text)
            if progress:
                secs = int(time.time() - t0)
                txt = f"{label}: Claude analizuje nuty… {secs} s" if not chars else \
                    f"{label}: Claude zapisuje odczyt… {chars // 1000} tys. znaków"
                progress(-1, txt)
        return stream.get_final_message()


def read_with_claude(images: list, prompt: str, settings: dict, title: str = "",
                     progress: Callable | None = None, cancelled: Callable | None = None) -> ApiResult:
    import anthropic
    key = get_key()
    if not key:
        raise ApiError("Brak klucza API. Wpisz go w Ustawienia → Asystent AI (klucz z console.anthropic.com).")
    model = current_model(settings.get("claude_model"))
    effort = settings.get("claude_effort") or "high"
    rounds = int(settings.get("claude_fix_rounds", 2))
    client = anthropic.Anthropic(api_key=key, timeout=900.0, max_retries=2)
    content: list = []
    for k, im in enumerate(images, 1):
        content.append({"type": "text", "text": f"Obraz {k}: {im.label}"})
        content.append(_image_block(im.path))
    content.append({"type": "text", "text": prompt})
    messages: list = [{"role": "user", "content": content}]
    pin, pout = prices(model)
    res = ApiResult({}, [], 0, model=model)
    piece = None
    probs: list[Problem] = []
    try:
        for r in range(rounds + 1):
            label = "Odczyt" if r == 0 else f"Poprawki (runda {r})"
            msg = _call(client, model, effort, messages, progress, cancelled, label)
            u = msg.usage
            cached_w = getattr(u, "cache_creation_input_tokens", 0) or 0
            cached_r = getattr(u, "cache_read_input_tokens", 0) or 0
            res.input_tokens += u.input_tokens + cached_w + cached_r
            res.output_tokens += u.output_tokens
            res.usd += (u.input_tokens * pin + cached_w * pin * 1.25 + cached_r * pin * CACHE_READ + u.output_tokens * pout) / 1e6
            res.rounds = r + 1
            if msg.stop_reason == "refusal":
                raise ApiError("Claude odmówił odczytu tego obrazu (filtr bezpieczeństwa). Spróbuj wariantu przez czat.")
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            res.texts.append(text)
            messages.append({"role": "assistant", "content": msg.content})
            try:
                data = extract_json(text)
            except JSONImportError as exc:
                if piece is None and r < rounds and msg.stop_reason != "max_tokens":
                    messages.append({"role": "user", "content": only_json()})
                    continue
                raise ApiError(f"Odpowiedź nie zawiera poprawnego JSON: {exc}") from exc
            if piece is None:
                piece = normalize(data)
            else:
                merge_fix(piece, data)
            probs = [p for p in check(piece) if p.hard]
            if not probs or r == rounds:
                break
            messages.append({"role": "user", "content": correction_prompt(probs, title)})
    except anthropic.AuthenticationError as exc:
        raise ApiError("Klucz API jest nieprawidłowy albo został unieważniony (Ustawienia → Asystent AI).") from exc
    except anthropic.PermissionDeniedError as exc:
        raise ApiError(f"Klucz nie ma dostępu do modelu {model}: {exc.message}") from exc
    except anthropic.RateLimitError as exc:
        raise ApiError("Przekroczony limit zapytań konta API – spróbuj za kilka minut.") from exc
    except anthropic.BadRequestError as exc:
        m = exc.message or ""
        if "credit" in m.lower():
            raise ApiError("Brak środków na koncie API (console.anthropic.com → Billing).") from exc
        raise ApiError(f"Serwer odrzucił zapytanie: {m}") from exc
    except anthropic.APIStatusError as exc:
        raise ApiError(f"Błąd serwera Anthropic ({exc.status_code}) – spróbuj później.") from exc
    except anthropic.APIConnectionError as exc:
        raise ApiError("Brak połączenia z serwerem Anthropic – sprawdź internet.") from exc
    if piece is None:
        raise ApiError("Nie otrzymano odczytu.")
    res.piece, res.problems = piece, probs
    return res
