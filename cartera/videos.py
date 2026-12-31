"""Vídeos de YouTube sobre una compañía: análisis, entrevistas y pódcast, también de terceros.

Solo se pregunta a Google cuando la persona pulsa «Buscar vídeos», y recibe justo el texto que ella
ve en la casilla. Cada orden es una lista de YouTube, sin tocar. Sus normas no dejan guardar un dato
más de 30 días sin refrescarlo: ver docs/videos.md.
"""

import re
from collections.abc import Collection, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html import unescape
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import companies, keys
from .db import engine
from .models import User, Video, VideoImage, VideoSearch

URL = "https://youtube.googleapis.com/youtube/v3/"
IMAGES = "https://i.ytimg.com/"
MAX_IMAGE = 200_000
KEEP = timedelta(days=30)
AGAIN = timedelta(minutes=10)  # la misma búsqueda, antes de esto, no gasta otra consulta
MOST = 25  # por cada orden
BATCH = 50  # los que admite YouTube en una consulta de datos
LONGEST = 100
NEWEST, RELEVANT = "recientes", "relevantes"
_TIME = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", re.ASCII)
_ID = re.compile(r"[\w-]{11}", re.ASCII)

OFFLINE = "No se pudo conectar con YouTube."
STRANGE = "No se entiende la respuesta de YouTube."
REASONS = (
    ({"API_KEY_INVALID", "keyInvalid", "keyExpired"},
     "Google no acepta la clave. Revísala en Ajustes."),
    ({"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "RATE_LIMIT_EXCEEDED"},
     "Se han acabado las consultas gratuitas de YouTube por hoy. Google las renueva cada día."),
    ({"accessNotConfigured", "SERVICE_DISABLED"},
     "Falta activar «YouTube Data API v3» en el proyecto de Google de tu clave."),
    ({"API_KEY_SERVICE_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED", "API_KEY_HTTP_REFERRER_BLOCKED"},
     "La clave tiene restricciones que impiden usarla aquí. Revísalas en Google Cloud."),
)


class VideoError(Exception):
    """Mensaje propio, apto para enseñarlo."""


@dataclass(frozen=True)
class Found:
    id: str
    title: str
    channel: str
    published_at: datetime
    image: str = ""  # dirección de la miniatura
    seconds: int | None = None  # las búsquedas no la dan


def configured() -> bool:
    return bool(keys.get("YOUTUBE_KEY"))


def suggestion(name: str, traded: Iterable[tuple[str, str]], miner: bool) -> str:
    """Qué buscar de una compañía, si la persona no escribe otra cosa.

    `traded` son pares de bolsa y símbolo. Un símbolo sin su bolsa trae vídeos ajenos, así que si no
    se sabe en cuál cotiza no se usa. Un nombre de una palabra también va acompañado.
    """
    words = re.sub(r'["|]', " ", name).split()
    while len(words) > 1 and companies.plain(words[-1]).strip(".,") in companies.LEGAL:
        words.pop()
    text = f'"{" ".join(words)}"'.replace(',"', '"')
    if len(words) == 1:
        text += " mining" if miner else " stock"
    text = text[:LONGEST]
    good = [x for x in dict.fromkeys(traded) if re.fullmatch(r"[A-Za-z0-9]{1,6}", x[1])]
    for exchange, symbol in good[:2]:
        more = f'|"{exchange} {symbol.upper()}"'
        if len(text) + len(more) <= LONGEST:
            text += more
    return text


def _outdated(text: str, suggested: str) -> bool:
    """La propuesta de la primera versión, con el símbolo sin bolsa, que nadie cambió a mano."""
    name = re.escape(suggested.split("|")[0])
    return bool(re.fullmatch(rf'{name}\|"[A-Z]{{2,6}} stock"', text))


def clean(text: str) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:LONGEST]


# --- YouTube -----------------------------------------------------------------------------------


def _problem(response: httpx.Response) -> str:
    """El motivo en palabras propias. El texto de Google no se enseña ni se anota."""
    try:
        error = response.json()["error"]
        given = {x.get("reason") for x in [*error.get("errors", []), *error.get("details", [])]}
    except (ValueError, KeyError, TypeError, AttributeError):
        given = set()
    if response.status_code == 429:
        given.add("rateLimitExceeded")
    return next(
        (text for reasons, text in REASONS if reasons & given),
        f"YouTube respondió con el error {response.status_code}.",
    )


def _ask(client: httpx.Client, what: str, params: dict[str, str | int]) -> list[Found]:
    try:
        response = client.get(URL + what, params={"part": "snippet", **params})
    except httpx.HTTPError as exc:
        raise VideoError(OFFLINE) from exc
    if response.status_code != 200:
        raise VideoError(_problem(response))
    try:
        items = [_read(x) for x in response.json().get("items", [])]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise VideoError(STRANGE) from exc
    return list({x.id: x for x in items if x}.values())


def _read(item: dict[str, Any]) -> Found | None:
    code = item["id"]["videoId"] if isinstance(item["id"], dict) else item["id"]
    if not _ID.fullmatch(code):  # acaba en una dirección
        return None
    data = item["snippet"]
    # En las búsquedas, YouTube manda los títulos escritos para HTML («&amp;»).
    title, channel = (unescape(data[k]).replace("\x00", "") for k in ("title", "channelTitle"))
    image = ((data.get("thumbnails") or {}).get("medium") or {}).get("url") or ""
    return Found(
        code, title[:200], channel[:200], datetime.fromisoformat(data["publishedAt"]), image,
        _seconds((item.get("contentDetails") or {}).get("duration")),
    )


def _seconds(text: str | None) -> int | None:
    """De «PT1H2M3S» a segundos. Un directo sin terminar no tiene duración o da cero."""
    found = _TIME.fullmatch(text or "")
    if not found:
        return None
    days, hours, minutes, seconds = (int(x or 0) for x in found.groups())
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds or None


def clock(seconds: int) -> str:
    """«15:51» o «1:02:03»."""
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


def _image(client: httpx.Client, address: str) -> bytes | None:
    """La miniatura tal cual, o nada: sin ella el vídeo se enseña igual."""
    if urlsplit(address)[:2] != urlsplit(IMAGES)[:2]:
        return None
    body = b""
    try:
        with client.stream("GET", address) as response:
            if response.status_code != 200:
                return None
            for part in response.iter_bytes():
                body += part
                if len(body) > MAX_IMAGE:
                    return None
    except (httpx.HTTPError, httpx.InvalidURL):
        return None
    return body if body.startswith(b"\xff\xd8\xff") else None  # un JPEG


def _images(found: Collection[Found]) -> dict[str, bytes]:
    """Se piden al buscar, y no desde la ficha: así, abrirla no avisa a Google. Sin la clave."""
    with httpx.Client(timeout=5) as client, ThreadPoolExecutor(8) as pool:
        bodies = pool.map(lambda x: _image(client, x.image), found)
        return {x.id: body for x, body in zip(found, bodies, strict=True) if body}


# --- Lo guardado -------------------------------------------------------------------------------


def _rows(session: Session, user: User, known: Collection[str]) -> list[Video]:
    return list(session.scalars(
        select(Video).where(Video.user_id == user.id, Video.company_key.in_(known))
        .order_by(Video.favorite.desc(), Video.id)
    ))


def _last(session: Session, user: User, known: Collection[str]) -> VideoSearch | None:
    return session.scalar(
        select(VideoSearch).where(
            VideoSearch.user_id == user.id, VideoSearch.company_key.in_(known)
        ).order_by(VideoSearch.asked_at.desc().nulls_last(), VideoSearch.id.desc()).limit(1)
    )


def search(
    session: Session, user: User, key: str, known: Collection[str], text: str,
    now: datetime | None = None,
) -> None:
    """Pregunta a YouTube y guarda el resultado, o el motivo del fallo sin perder lo anterior.

    `known` son todas las claves que ha tenido la compañía: lo guardado con ellas pasa a `key`.
    """
    now = now or datetime.now(UTC)
    last = _last(session, user, known)
    if last and last.text == text and not last.error and last.asked_at and (
        now - last.asked_at < AGAIN
    ):
        return
    saved = [v.youtube_id for v in _rows(session, user, known) if v.favorite]
    have = set(session.scalars(
        select(Video.youtube_id).join(VideoImage, VideoImage.video_id == Video.id).where(
            Video.user_id == user.id, Video.company_key.in_(known),
            VideoImage.fetched_at > now - KEEP / 2,
        )
    ))
    error, lists, details, images = "", {}, [], {}
    try:
        with httpx.Client(timeout=15, headers={
            # En la cabecera y no en la dirección, que podría acabar en un registro.
            "X-Goog-Api-Key": keys.get("YOUTUBE_KEY"),
        }) as client:
            for order, name in ((NEWEST, "date"), (RELEVANT, "relevance")):
                lists[order] = _ask(client, "search", {
                    "q": text, "type": "video", "order": name, "maxResults": MOST,
                })
            # La duración no viene en la búsqueda, y los favoritos pueden no salir en ella.
            wanted = list(dict.fromkeys([x.id for f in lists.values() for x in f] + saved))
            for n in range(0, len(wanted), BATCH):
                details += _ask(client, "videos", {
                    "part": "snippet,contentDetails", "id": ",".join(wanted[n:n + BATCH]),
                })
        every = {x.id: x for found in (*lists.values(), details) for x in found}
        images = _images([x for x in every.values() if x.id not in have])
    except VideoError as exc:
        error = str(exc)

    # Dos pulsaciones a la vez no deben guardar lo mismo dos veces.
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    session.expire_all()
    last = _last(session, user, known) or VideoSearch(user_id=user.id)
    last.company_key, last.text, last.error = key, text, error
    session.execute(delete(VideoSearch).where(
        VideoSearch.user_id == user.id, VideoSearch.company_key.in_(known),
        VideoSearch.id != last.id,
    ))
    session.add(last)
    if not error:
        last.asked_at = now
        _keep(session, user, key, known, lists, details, images, now)
    session.commit()


def _keep(
    session: Session, user: User, key: str, known: Collection[str],
    lists: dict[str, list[Found]], details: list[Found], images: dict[str, bytes],
    now: datetime,
) -> None:
    rows: dict[str, Video] = {}
    for row in _rows(session, user, known):  # primero los favoritos
        if row.youtube_id in rows:
            session.delete(row)
        else:
            rows[row.youtube_id] = row
    session.flush()
    ranks = {o: {x.id: n for n, x in enumerate(found)} for o, found in lists.items()}
    fresh = {x.id: x for x in [*lists[RELEVANT], *lists[NEWEST], *details]}
    for code, row in rows.items():
        if code in fresh:
            continue
        if row.favorite:  # YouTube ya no lo da: borrado o privado
            row.company_key, row.newest, row.relevant = key, None, None
            row.title, row.channel, row.published_at, row.seconds = "", "", None, None
            session.execute(delete(VideoImage).where(VideoImage.video_id == row.id))
        else:
            session.delete(row)
    for code, x in fresh.items():
        row = rows.get(code) or Video(user_id=user.id, youtube_id=code, favorite=False)
        row.company_key, row.title, row.channel = key, x.title, x.channel
        row.published_at, row.fetched_at = x.published_at, now
        row.seconds = x.seconds
        row.newest, row.relevant = ranks[NEWEST].get(code), ranks[RELEVANT].get(code)
        session.add(row)
        rows[code] = row
    session.flush()
    for code, body in images.items():
        session.merge(VideoImage(video_id=rows[code].id, body=body, fetched_at=now))


def picture(session: Session, video: Video) -> bytes | None:
    found = session.get(VideoImage, video.id)
    return found.body if found else None


def tidy(now: datetime | None = None) -> None:
    """Borra lo que lleva 30 días sin refrescarse. De un favorito queda solo qué vídeo es."""
    limit = (now or datetime.now(UTC)) - KEEP
    old = Video.fetched_at < limit
    with Session(engine()) as session:
        session.execute(delete(VideoImage).where(VideoImage.fetched_at < limit))
        session.execute(delete(Video).where(old, ~Video.favorite))
        session.execute(update(Video).where(old, Video.title != "").values(
            title="", channel="", published_at=None, seconds=None, newest=None,
            relevant=None,
        ))
        session.commit()


@dataclass(frozen=True)
class Shelf:
    """Lo que enseña la ficha."""

    text: str  # lo que se buscará
    last: VideoSearch | None
    items: list[Video]
    order: str
    only: bool  # solo los favoritos
    favorites: int
    pictures: set[int]  # los que tienen miniatura


def shelf(
    session: Session, user: User, known: Collection[str], suggested: str, order: str, only: bool,
) -> Shelf:
    last = _last(session, user, known)
    rows = list({v.youtube_id: v for v in reversed(_rows(session, user, known))}.values())
    favorites = [v for v in rows if v.favorite]
    order = RELEVANT if order == RELEVANT else NEWEST
    far = len(rows) + MOST

    def place(v: Video) -> tuple[float, float]:
        when = -v.published_at.timestamp() if v.published_at else float("inf")
        if order == RELEVANT:
            return (far if v.relevant is None else v.relevant), when
        # Los favoritos juntan varias búsquedas: ahí manda la fecha, no el puesto en la última.
        return (when, 0) if only else (far if v.newest is None else v.newest, when)

    items = favorites if only else [
        v for v in rows if (v.relevant if order == RELEVANT else v.newest) is not None
    ]
    return Shelf(
        last.text if last and not _outdated(last.text, suggested) else suggested, last,
        sorted(items, key=place), order, only,
        len(favorites),
        set(session.scalars(
            select(VideoImage.video_id).where(VideoImage.video_id.in_([v.id for v in items]))
        )),
    )
