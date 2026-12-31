"""Conexión con un modelo de IA elegido por quien instala la aplicación. Apagada si no se configura.

No hay ningún proveedor preferido ni ninguna dirección escrita aquí: todo sale de `keys.py`. Este
módulo solo recibe texto ya preparado; qué texto se envía se decide en `agents.py` y `gather.py`.
"""

import base64
import binascii
import json
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

import httpx

from . import keys
from .models import User

ANTHROPIC, OPENAI, GEMINI, COMPATIBLE = "anthropic", "openai", "gemini", "compatible"
PROVIDERS = {
    ANTHROPIC: "Claude (Anthropic)", OPENAI: "OpenAI", GEMINI: "Gemini (Google)",
    COMPATIBLE: "Modelo compatible o local",
}
# Las otras IA llevan un número desde el 2: sus ajustes son AI2_…, AI3_…
SLOT = r"[2-9]|[1-9][0-9]{1,2}"
_SLOT_NAME = re.compile(rf"AI({SLOT})_(?:PROVIDER|KEY|MODEL)")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "host.docker.internal"}
MAX_OUTPUT = 24_000  # incluye lo que el modelo razona antes de contestar
DEFAULT_LIMIT = Decimal(5)
MILLION = Decimal(1_000_000)
# Escribir la caché de Anthropic cuesta un 25 % más que la entrada normal.
CACHE_WRITE = Decimal("1.25")
CACHE_READ = Decimal("0.1")  # como mucho: algunos modelos cobran menos

# Modelo que busca y lee la información oficial, con sus precios. Solo con Claude.
SEARCH_MODEL, SEARCH_IN, SEARCH_OUT = "claude-sonnet-5-6", Decimal(2), Decimal(10)
SEARCH_PRICE = Decimal("0.01")  # USD por búsqueda
SEARCH_OUTPUT = 16_000
COPY_BYTES = 40_000_000  # de un documento más grande no se guarda copia
CONTEXT = 1_000_000  # lo más que puede leer el modelo de una vez

Read = Callable[[str], str]  # de dónde salen los ajustes

_pause: Callable[[float], None] = time.sleep


class AIError(Exception):
    """Mensaje apto para el usuario: nunca incluye la clave ni lo que se ha enviado."""

    def __init__(self, message: str, uncertain: bool = False, cause: str = "") -> None:
        super().__init__(message)
        self.uncertain = uncertain  # puede que el proveedor haya cobrado la petición
        self.cause = cause  # clave de `CAUSES`, si se reconoce


@dataclass(frozen=True)
class Settings:
    provider: str
    url: str
    model: str
    price_in: Decimal  # USD por millón de tokens
    price_out: Decimal
    limit: Decimal  # USD como máximo por análisis
    key: str = field(default="", repr=False)
    output: int = MAX_OUTPUT  # lo más que puede escribir, contando lo que razona

    @property
    def name(self) -> str:
        return PROVIDERS[self.provider]

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""

    @property
    def local(self) -> bool:
        return self.host in LOCAL_HOSTS

    def worst(self, characters: int) -> Decimal:
        """Coste máximo de una llamada, contando un token cada tres caracteres."""
        return (
            Decimal(characters) / 3 * CACHE_WRITE * self.price_in + self.output * self.price_out
        ) / MILLION


@dataclass(frozen=True)
class Reply:
    text: str
    tokens_in: int
    tokens_out: int
    cost: Decimal
    # Parte de `tokens_in` que se guardó en la caché o se leyó de ella, si el proveedor lo dice.
    cache_write: int = 0
    cache_read: int = 0


def _amount(name: str, default: Decimal | None = None, read: Read = keys.get) -> Decimal:
    raw = read(name).strip().replace(",", ".")
    if not raw and default is not None:
        return default
    try:
        value = Decimal(raw)
    except InvalidOperation:
        value = Decimal(-1)
    if not value.is_finite() or value < 0:
        raise AIError(f"{name} debe ser un número, por ejemplo 2.5.")
    return value


def _check_url(url: str) -> None:
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        host = None
    if not host or parts.username or parts.query or parts.fragment:
        raise AIError("AI_URL no es una dirección válida.")
    if parts.scheme != "https" and not (parts.scheme == "http" and host in LOCAL_HOSTS):
        raise AIError("AI_URL debe empezar por https://, salvo un modelo en este mismo equipo.")


def origin(url: str) -> tuple[str, str]:
    try:
        parts = urlsplit(url.strip())
        return parts.scheme, parts.netloc.lower()
    except ValueError:
        return "", url


def settings_for(user: User, read: Read = keys.get, slot: str = "") -> Settings | None:
    """La conexión de este usuario, o None si está apagada. La clave es de una sola persona.

    `slot` elige una de las otras IA de `slots()`, que sirven para comparar análisis.
    """
    prefix = f"AI{slot}_"

    def value(name: str) -> str:
        return read(prefix + name).strip()

    provider, email = value("PROVIDER").lower(), value("USER_EMAIL").lower()
    if not provider or email != user.email:
        return None
    if provider not in PROVIDERS:
        raise AIError(f"{prefix}PROVIDER debe ser uno de estos: {', '.join(PROVIDERS)}.")
    url = value("URL").rstrip("/")
    _check_url(url)
    model, key = value("MODEL"), value("KEY")
    if not model:
        raise AIError(f"Falta {prefix}MODEL, el nombre del modelo.")
    if slot and not key and origin(url) == origin(read("AI_URL")):
        key = read("AI_KEY").strip()  # otro modelo del mismo proveedor: va al mismo sitio
    local = urlsplit(url).hostname in LOCAL_HOSTS
    if not key and not local:
        raise AIError(f"Falta {prefix}KEY, la clave de API.")
    # Un modelo local no cobra por uso. En los demás, sin precio no se puede limitar el gasto.
    free = Decimal(0) if local else None
    return Settings(
        provider, url, model, _amount(prefix + "PRICE_INPUT", free, read),
        _amount(prefix + "PRICE_OUTPUT", free, read),
        _amount(prefix + "MAX_USD", DEFAULT_LIMIT, read), key,
    )


def used_slots() -> set[str]:
    """Los números puestos alguna vez. Una IA quitada deja el suyo, vacío, para no repetirlo."""
    return {m[1] for name in keys.names() if (m := _SLOT_NAME.fullmatch(name))}


def slots() -> list[str]:
    """Las otras IA de la lista, en el orden en que se añadieron, aunque estén apagadas."""
    return sorted((
        n for n in used_slots()
        if any(keys.get(f"AI{n}_{x}") for x in ("PROVIDER", "KEY", "MODEL"))
    ), key=int)


def others(user: User) -> dict[str, Settings]:
    """Las demás IA que se pueden usar para comparar. Una mal configurada se calla: lo dice Ajustes.
    """
    out = {}
    for slot in slots():
        try:
            found = settings_for(user, slot=slot)
        except AIError:
            continue
        if found:
            out[slot] = found
    return out


_FAMILY = re.compile(r"(claude|gemini|gpt)-(.+)")


def model_name(model: str) -> str:
    """El modelo como lo llama la gente: «Claude Opus 5.6» y no «claude-opus-5-6»."""
    found = _FAMILY.fullmatch(model)
    if not found:
        return model
    rest = re.sub(r"-\d{8}$", "", found[2])
    rest = re.sub(r"(?<=\d)-(?=\d)", ".", rest).replace("-", " ")
    family = "GPT" if found[1] == "gpt" else found[1].title()
    return f"{family} {rest.title()}"


def _written(prompt: str, schema: dict) -> str:
    shape = json.dumps(schema, ensure_ascii=False)
    return f"{prompt}\n\nResponde solo con un JSON que cumpla este esquema:\n{shape}"


def only_json(text: str) -> str:
    """El objeto JSON, sin las comillas de código ni las frases que lo rodeen."""
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else text


def _cached(text: str) -> dict:
    return {"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}


def _request(
    s: Settings, system: str, prompt: str, schema: dict, shared: Sequence[str], strict: bool
) -> tuple[str, dict, dict]:
    if s.provider == ANTHROPIC:
        last = prompt if strict else _written(prompt, schema)
        return f"{s.url}/v1/messages", {
            "x-api-key": s.key, "anthropic-version": "2026-10-21",
        }, {
            "model": s.model, "max_tokens": s.output,
            # Las fuentes van en `system` y se repiten en cada agente: con caché salen más baratas.
            "system": [_cached(system)],
            "messages": [{"role": "user", "content": [
                *map(_cached, shared), {"type": "text", "text": last},
            ] if shared else last}],
            **({"output_config": {"format": {"type": "json_schema", "schema": schema}}}
               if strict else {}),
        }
    prompt = "".join([*shared, prompt])
    if s.provider == OPENAI:
        return f"{s.url}/v1/responses", {"authorization": f"Bearer {s.key}"}, {
            "model": s.model, "instructions": system, "input": prompt, "store": False,
            "max_output_tokens": s.output,
            "text": {"format": {
                "type": "json_schema", "name": "respuesta", "strict": True, "schema": schema,
            }},
        }
    if s.provider == GEMINI:
        return f"{s.url}/v1beta/models/{s.model}:generateContent", {"x-goog-api-key": s.key}, {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "maxOutputTokens": s.output,
                "responseFormat": {"text": {"mimeType": "application/json", "schema": schema}},
            },
        }
    # Muchos servidores locales no admiten esquemas, así que el esquema va también en el texto.
    text = _written(prompt, schema)
    return f"{s.url}/v1/chat/completions", (
        {"authorization": f"Bearer {s.key}"} if s.key else {}
    ), {
        "model": s.model, "max_tokens": s.output, "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
    }


def _read(s: Settings, data: dict) -> tuple[str, bool, int, Decimal, int]:
    """Texto, si está completo, tokens de entrada, los que se pagan y tokens de salida."""
    if s.provider == ANTHROPIC:
        usage = data["usage"]
        written = usage.get("cache_creation_input_tokens") or 0
        cached = usage.get("cache_read_input_tokens") or 0
        plain = usage["input_tokens"]
        paid = plain + written * CACHE_WRITE + cached * CACHE_READ
        text = "".join(b["text"] for b in data["content"] if b["type"] == "text")
        return text, data["stop_reason"] == "end_turn", plain + written + cached, paid, \
            usage["output_tokens"]
    if s.provider == OPENAI:
        text = "".join(
            part["text"] for item in data["output"] if item["type"] == "message"
            for part in item["content"] if part["type"] == "output_text"
        )
        usage = data["usage"]
        read = usage["input_tokens"]
        return text, data["status"] == "completed", read, Decimal(read), usage["output_tokens"]
    if s.provider == GEMINI:
        usage, answer = data["usageMetadata"], (data.get("candidates") or [{}])[0]
        parts = answer.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        out = (usage.get("candidatesTokenCount") or 0) + (usage.get("thoughtsTokenCount") or 0)
        read = usage["promptTokenCount"]
        return text, answer.get("finishReason") == "STOP", read, Decimal(read), out
    choice, usage = data["choices"][0], data.get("usage") or {}
    read = usage.get("prompt_tokens") or 0
    return choice["message"]["content"] or "", choice.get("finish_reason") == "stop", \
        read, Decimal(read), usage.get("completion_tokens") or 0


STATUS = {
    400: "El proveedor no aceptó la petición y la aplicación no reconoce el motivo.",
    401: "El proveedor rechazó la clave.",
    402: "La cuenta del proveedor no tiene saldo.",
    403: "La clave no tiene permiso para usar este modelo.",
    404: "El proveedor no encuentra el modelo o la dirección: revisa AI_MODEL y AI_URL.",
    413: "Los documentos son demasiado largos para este modelo.",
    429: "El proveedor ha puesto un límite de uso o la cuenta no tiene saldo. Prueba más tarde.",
}


NO_SEARCH = (
    "El proveedor no aceptó la búsqueda. Comprueba que la búsqueda web está permitida en su "
    "consola, o empieza de nuevo sin marcarla y añade tú los documentos."
)


CREDIT, SPENDING, LENGTH, SCHEMA, MODEL = "saldo", "limite", "tamano", "formato", "modelo"
WORKSPACE = "espacio"
CAUSES = {
    CREDIT: "La cuenta del proveedor no tiene saldo. Recárgala en su web y vuelve a intentarlo: lo "
            "que ya está hecho no se repite.",
    SPENDING: "La cuenta del proveedor ha llegado a su límite de gasto, aunque quede saldo. Súbelo "
              "en su web o espera a que se renueve: lo que ya está hecho no se repite.",
    WORKSPACE: "El espacio de trabajo de esta clave ha llegado a su propio límite de gasto, que "
               "no es el general de la cuenta. Súbelo en la web del proveedor, dentro de ese "
               "espacio: lo que ya está hecho no se repite.",
    LENGTH: "Los documentos son demasiado largos para este modelo.",
    SCHEMA: "El proveedor no admite el formato de respuesta que pide la aplicación.",
    MODEL: "El proveedor no acepta el modelo elegido: revisa AI_MODEL.",
}
# Cómo lo dicen los proveedores, en su mensaje o en su código. El primero que encaje.
_SIGNS = (
    (CREDIT, re.compile(r"credit[ _]balance|insufficient[ _](quota|credit)|billing_error")),
    (WORKSPACE, re.compile(r"workspace.{0,20}(usage|spend)")),
    (SPENDING, re.compile(r"usage limits|spend(ing)?[ _]limit")),
    (LENGTH, re.compile(r"prompt is too long|context_length|context window|maximum context"
                        r"|exceeds the maximum number of tokens")),
    (SCHEMA, re.compile(r"compiled grammar|grammar compilation|schema is too complex"
                        r"|output_config\.format|invalid_json_schema")),
    (MODEL, re.compile(r"\bmodel:|model_not_found|does not support")),
)


def _said(s: Settings, response: httpx.Response, body: dict) -> str:
    """Lo que alega el proveedor, si no repite la clave ni nada de lo que se le ha enviado."""
    try:
        text = " ".join(str(response.json()["error"]["message"]).split())[:200]
    except (ValueError, KeyError, TypeError):
        return ""
    sent = " ".join(json.dumps(body, ensure_ascii=False).split())
    # Entre comillas suele ir el valor rechazado.
    text = re.sub(r"(['\"`«“]).+?(['\"`»”])", "[…]", text)
    windows = (text[i:i + 24] for i in range(max(len(text) - 23, 1)))
    if (s.key and s.key[:8] in text) or "@" in text or any(w in sent for w in windows):
        return ""
    return text


def _cause(response: httpx.Response) -> str:
    """Por qué rechaza la petición. Su texto no sale de aquí: puede citar lo enviado."""
    try:
        said = response.json()["error"]
        details = said.get("details")
        code = details.get("error_code") if isinstance(details, dict) else ""
        text = " ".join(str(x) for x in (
            said.get("type"), said.get("code"), code, said.get("message"))).lower()
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""
    return next((cause for cause, sign in _SIGNS if sign.search(text)), "")


def _post(s: Settings, url: str, headers: dict, body: dict) -> Any:
    for attempt in range(2):
        try:
            response = httpx.post(
                url, headers=headers, json=body, timeout=httpx.Timeout(600, connect=20)
            )
        except httpx.ConnectError as exc:
            raise AIError(f"No se pudo conectar con {s.host}.") from exc
        except httpx.HTTPError as exc:
            raise AIError(f"Se cortó la conexión con {s.host}.", uncertain=True) from exc
        cause = _cause(response) if response.status_code != 200 else ""
        if attempt or cause in (CREDIT, WORKSPACE, SPENDING) or not (
            response.status_code == 429 or response.status_code >= 500
        ):
            break
        _pause(20)
    if cause:
        raise AIError(CAUSES[cause], cause=cause)
    if response.status_code == 400 and "tools" in body:
        raise AIError(NO_SEARCH)
    if response.status_code == 400 and (said := _said(s, response, body)):
        raise AIError(f"El proveedor no aceptó la petición. Lo que dice: {said}")
    if response.status_code != 200:
        raise AIError(STATUS.get(
            response.status_code, f"El proveedor respondió con el error {response.status_code}."
        ))
    try:
        return response.json()
    except ValueError as exc:
        raise AIError("No se entiende la respuesta del proveedor.", uncertain=True) from exc


def ask(
    s: Settings, system: str, prompt: str, schema: dict, shared: Sequence[str] = (),
    strict: bool = True,
) -> Reply:
    """Una pregunta, una respuesta en JSON. Sin herramientas: el modelo no puede hacer nada más.

    `shared` va delante de la pregunta y es igual en varias peticiones seguidas: Anthropic lo guarda
    en caché. Con `strict=False`, a Anthropic se le pide el formato por escrito, porque cambiar el
    esquema entre peticiones borra la caché de todo lo demás. Quien pregunta comprueba la respuesta.
    """
    url, headers, body = _request(s, system, prompt, schema, shared, strict)
    try:
        data = _post(s, url, headers, body)
    except AIError as exc:
        if exc.cause != SCHEMA or s.provider != ANTHROPIC:
            raise
        # Un formato demasiado grande se rechaza sin contestar. Se pide por escrito, y quien
        # pregunta comprueba la respuesta igual que siempre.
        url, headers, body = _request(s, system, prompt, schema, shared, False)
        data = _post(s, url, headers, body)
    try:
        text, complete, read, paid, out = _read(s, data)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise AIError("No se entiende la respuesta del proveedor.", uncertain=True) from exc
    cost = (paid * s.price_in + out * s.price_out) / MILLION
    usage = data["usage"] if s.provider == ANTHROPIC else {}
    # Una respuesta cortada o rechazada se cobra igual, y llega como texto vacío.
    return Reply(
        text if complete else "", read, out, cost, usage.get("cache_creation_input_tokens") or 0,
        usage.get("cache_read_input_tokens") or 0,
    )


# --- Búsqueda en webs oficiales ----------------------------------------------------------------


def searcher(s: Settings, read: Read = keys.get) -> Settings | None:
    """La conexión para buscar documentos, o None si el proveedor no lo ofrece o está apagada."""
    model = read("AI_SEARCH_MODEL").strip() or SEARCH_MODEL
    if s.provider != ANTHROPIC or model.lower() == "no":
        return None
    if model == SEARCH_MODEL:
        return replace(
            s, model=model, price_in=_amount("AI_SEARCH_PRICE_INPUT", SEARCH_IN, read),
            price_out=_amount("AI_SEARCH_PRICE_OUTPUT", SEARCH_OUT, read),
        )
    if model == s.model:
        return s
    return replace(
        s, model=model, price_in=_amount("AI_SEARCH_PRICE_INPUT", read=read),
        price_out=_amount("AI_SEARCH_PRICE_OUTPUT", read=read),
    )


@dataclass(frozen=True)
class Quote:
    text: str
    page: int | None  # solo en los PDF


@dataclass(frozen=True)
class Copy:
    """El documento que abrió el proveedor, como venía en su respuesta."""

    kind: str  # pdf o txt
    body: bytes = field(repr=False)


@dataclass(frozen=True)
class Browsed:
    text: str
    quotes: list[Quote]
    tokens_in: int
    tokens_out: int
    cost: Decimal
    pages: str = ""  # el texto de las páginas abiertas, sin los PDF
    problem: str = ""  # código con el que el proveedor explica que no pudo abrir la última
    cache_write: int = 0
    cache_read: int = 0
    searches: int = 0
    copy: Copy | None = None  # la última página o PDF que se abrió
    # Dirección de cada página abierta y su texto, que en un PDF va vacío.
    opened: dict[str, str] = field(default_factory=dict)
    titles: dict[str, str] = field(default_factory=dict)
    # Dirección que se pidió abrir y la que se abrió: una web puede redirigir a otra.
    asked: dict[str, str] = field(default_factory=dict)
    files: dict[str, str] = field(default_factory=dict, repr=False)  # PDF, en base64
    complete: bool = True  # False si la respuesta se cortó antes de terminar


def browse(
    s: Settings, system: str, prompt: str, domains: list[str], searches: int, fetches: int,
    files: Sequence[str] = (),
) -> Browsed:
    """Busca o lee páginas, solo en esos dominios. Lo hacen los servidores del proveedor.

    En los de `files` se pueden abrir archivos, pero no buscar.

    Las citas las extrae la API del documento leído: no son texto que haya escrito el modelo.
    """
    # `direct` evita que el modelo ejecute código para filtrar las páginas.
    common = {"allowed_domains": domains, "allowed_callers": ["direct"]}
    readable = {**common, "allowed_domains": [*domains, *files]}
    tools: list[dict[str, Any]] = [{
        "type": "web_fetch_20260318", "name": "web_fetch", "max_uses": fetches,
        "max_content_tokens": 60_000, "citations": {"enabled": True}, **readable,
    }]
    if searches:
        tools.append({
            "type": "web_search_20260318", "name": "web_search", "max_uses": searches, **common,
        })
    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
    blocks: list[dict] = []
    tokens_in = tokens_out = cache_write = cache_read = searched = 0
    cost = Decimal(0)
    for _ in range(5):
        data = _post(s, f"{s.url}/v1/messages", {
            "x-api-key": s.key, "anthropic-version": "2026-10-21",
        }, {
            "model": s.model, "max_tokens": SEARCH_OUTPUT, "system": system, "tools": tools,
            "messages": messages,
            # Buscando, cada paso relee los anteriores. Un documento suelto se lee una sola vez, y
            # guardarlo en la caché costaría un 25 % más para nada.
            **({"cache_control": {"type": "ephemeral"}} if searches else {}),
        })
        try:
            usage, content, reason = data["usage"], data["content"], data["stop_reason"]
            written = usage.get("cache_creation_input_tokens") or 0
            cached = usage.get("cache_read_input_tokens") or 0
            used = (usage.get("server_tool_use") or {}).get("web_search_requests") or 0
            plain, out = usage["input_tokens"], usage["output_tokens"]
            cost += used * SEARCH_PRICE + (
                (plain + written * CACHE_WRITE + cached * CACHE_READ) * s.price_in
                + out * s.price_out
            ) / MILLION
            blocks += [b for b in content if isinstance(b, dict)]
        except (KeyError, TypeError, AttributeError) as exc:
            raise AIError("No se entiende la respuesta del proveedor.", uncertain=True) from exc
        tokens_in, tokens_out = tokens_in + plain + written + cached, tokens_out + out
        cache_write, cache_read = cache_write + written, cache_read + cached
        searched += used
        if reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": content})
    problem = ""
    for b in blocks:
        content = b.get("content")
        if b.get("type") == "web_fetch_tool_result" and isinstance(content, dict):
            problem = str(content.get("error_code") or "")
    return Browsed(
        "".join(b.get("text") or "" for b in blocks if b.get("type") == "text"),
        _quotes(blocks), tokens_in, tokens_out, cost, "\n".join(_pages(blocks)), problem,
        cache_write, cache_read, searched, _copy(blocks), _opened(blocks), _titles(blocks),
        _asked(blocks), _files(blocks), reason in ("end_turn", "stop_sequence"),
    )


def _copy(blocks: list[dict]) -> Copy | None:
    """El último documento abierto, sin pedirlo otra vez. Un PDF llega entero; una web, solo su
    texto y hasta el máximo que se lee."""
    for b in reversed(blocks):
        content = b.get("content")
        if b.get("type") != "web_fetch_tool_result" or not isinstance(content, dict):
            continue
        source = (content.get("content") or {}).get("source") or {}
        data = source.get("data")
        if not isinstance(data, str) or len(data) > COPY_BYTES * 4 // 3 + 4:
            return None
        if source.get("type") == "text":
            text = data.replace("\x00", "").strip()
            return Copy("txt", text.encode()) if text else None
        try:
            body = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            return None
        return Copy("pdf", body) if body.startswith(b"%PDF-") else None
    return None


def _pages(blocks: list[dict]) -> list[str]:
    pages = []
    for b in blocks:
        content = b.get("content")
        if b.get("type") == "web_fetch_tool_result" and isinstance(content, dict):
            source = (content.get("content") or {}).get("source") or {}
            if source.get("type") == "text":
                pages.append(source.get("data") or "")
    return pages


def _opened(blocks: list[dict]) -> dict[str, str]:
    out = {}
    for b in blocks:
        content = b.get("content")
        if b.get("type") == "web_fetch_tool_result" and isinstance(content, dict) and (
            url := content.get("url")
        ):
            source = (content.get("content") or {}).get("source") or {}
            out[str(url)] = str(source.get("data") or "") if source.get("type") == "text" else ""
    return out


def _titles(blocks: list[dict]) -> dict[str, str]:
    out = {}
    for b in blocks:
        content = b.get("content")
        if b.get("type") == "web_fetch_tool_result" and isinstance(content, dict) and (
            url := content.get("url")
        ):
            out[str(url)] = str((content.get("content") or {}).get("title") or "")
    return out


def _files(blocks: list[dict]) -> dict[str, str]:
    out = {}
    for b in blocks:
        content = b.get("content")
        if b.get("type") == "web_fetch_tool_result" and isinstance(content, dict):
            source = (content.get("content") or {}).get("source") or {}
            data = source.get("data")
            if source.get("type") == "base64" and isinstance(data, str) and content.get("url"):
                out[str(content["url"])] = data
    return out


def _asked(blocks: list[dict]) -> dict[str, str]:
    wanted = {
        b.get("id"): str(b["input"].get("url") or "") for b in blocks
        if b.get("type") == "server_tool_use" and isinstance(b.get("input"), dict)}
    return {
        url: str(b["content"]["url"]) for b in blocks
        if b.get("type") == "web_fetch_tool_result" and isinstance(b.get("content"), dict)
        and b["content"].get("url") and (url := wanted.get(b.get("tool_use_id")))}


def _quotes(blocks: list[dict]) -> list[Quote]:
    """Los fragmentos citados de las páginas leídas. Los de una búsqueda no valen: van cortados."""
    pages = _pages(blocks)
    found: dict[str, tuple[int, Quote]] = {}
    for b in blocks:
        for c in b.get("citations") or []:
            text = (c.get("cited_text") or "").replace("\x00", "").strip()
            if c.get("type") == "page_location":
                page = c.get("start_page_number")
                found.setdefault(text, (page or 0, Quote(text, page)))
            elif c.get("type") == "char_location" and any(text in p for p in pages):
                found.setdefault(text, (c.get("start_char_index") or 0, Quote(text, None)))
    return [q for text, (_, q) in sorted(found.items(), key=lambda x: x[1][0]) if text]
