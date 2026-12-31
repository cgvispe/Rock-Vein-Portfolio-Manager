"""Las conexiones que se administran en Ajustes: qué datos pide cada una, si están bien y su estado.

Las claves son de toda la instalación, así que solo las administra la primera cuenta creada. Una
clave guardada no se devuelve nunca a la pantalla.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import ai, config, keys, prices, refresh, sec, wires
from .models import Analysis, User

MAX_LENGTH = 300
MOST_AIS = 10  # además de la principal


class ConnectionProblem(Exception):
    """Mensaje apto para el usuario: nunca incluye lo escrito."""


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    hint: str = ""
    secret: bool = False
    options: tuple[tuple[str, str], ...] = ()
    advanced: bool = False


@dataclass(frozen=True)
class Service:
    key: str
    title: str
    use: str
    fields: tuple[Field, ...]
    owner: str = ""  # variable con el correo de quien puede usarla
    guide: str = ""
    group: str = ""
    feature: str = ""  # lo que se gana al encenderla
    where: str = ""  # dónde se consigue lo que pide
    price: str = ""
    tag: str = ""  # el precio en una o dos palabras
    page: str = ""  # sin claves: se hace en esta pantalla
    site: str = ""  # solo webs ya aprobadas; las demás se nombran en `where`
    slot: str = ""  # el número de una IA sin nombre

    @property
    def names(self) -> list[str]:
        return [f.name for f in self.fields] + ([self.owner] if self.owner else [])


# Las letras de cada distintivo. Son propias y no imitan ningún logotipo: ver docs/marcas.md.
MARKS = {
    "ia": "IA", ai.ANTHROPIC: "Cl", ai.OPENAI: "Oa", ai.GEMINI: "Ge", ai.COMPATIBLE: "Lo",
    "ibkr": "Ib", "degiro": "Dg", "sec": "SEC", "canales": "Nt", "eodhd": "Eo", "finnhub": "Fh",
    "youtube": "Yt",
}

# En este orden se enseñan en Ajustes.
GROUPS = {
    "datos": ("Proveedores de datos", "Precios, noticias y cuentas de las compañías."),
    "brokers": ("Brókers", "Traen tus posiciones y operaciones. Solo leen: no pueden operar."),
    "ia": ("Conectores de IA", "Escriben los análisis y leen las notas de prensa."),
}


AI_WHERE = (
    "Se crea una clave de API en la web del proveedor: Claude Console para Claude, la "
    "plataforma de desarrolladores de OpenAI o Google AI Studio para Gemini. Un modelo "
    "instalado en tu equipo no la necesita."
)
AI_COST = (
    "Es de pago: el proveedor cobra lo que gasta cada análisis, aparte de la suscripción "
    "a su chat. Tú pones un máximo por análisis. Un modelo en tu equipo no cobra."
)


def another(slot: str) -> Service:
    """Una IA sin nombre, con la que repetir un análisis y comparar. No busca ni lee noticias."""
    p = f"AI{slot}_"
    title = ai.model_name(keys.get(f"{p}MODEL")) or "IA sin nombre"
    return Service(
        f"ia{slot}", title, "Para repetir un análisis con otro modelo y comparar los resultados.",
        (
            Field(f"{p}PROVIDER", "Proveedor", options=(("", "Apagada"), *ai.PROVIDERS.items())),
            Field(f"{p}KEY", "Clave de API",
                  "Vacía, usa la de la IA principal si la dirección es la misma.", secret=True),
            Field(f"{p}MODEL", "Modelo"),
            Field(f"{p}URL", "Dirección", "Empieza por https://, salvo un modelo en tu equipo."),
            Field(f"{p}PRICE_INPUT", "Precio de lo que lee", "USD por millón de tokens."),
            Field(f"{p}PRICE_OUTPUT", "Precio de lo que escribe", "USD por millón de tokens."),
            Field(f"{p}MAX_USD", "Gasto máximo por análisis", "En USD. Vacío, 5."),
        ), f"{p}USER_EMAIL", "docs/agentes.md",
        group="ia", feature="Comparar un análisis entre varias IA",
        where=AI_WHERE, price=AI_COST, tag="De pago", slot=slot,
    )


# Las que hay siempre. Las IA sin nombres se suman en `services`.
SERVICES = {s.key: s for s in (
    Service(
        "ia", "Inteligencia artificial",
        "Para los análisis, la lectura de notas de prensa y el asistente de ayuda.",
        (
            Field("AI_PROVIDER", "Proveedor", options=(
                ("", "Apagada"), *ai.PROVIDERS.items(),
            )),
            Field("AI_KEY", "Clave de API", secret=True),
            Field("AI_MODEL", "Modelo"),
            Field("AI_URL", "Dirección", "Empieza por https://, salvo un modelo en tu equipo."),
            Field("AI_PRICE_INPUT", "Precio de lo que lee", "USD por millón de tokens."),
            Field("AI_PRICE_OUTPUT", "Precio de lo que escribe", "USD por millón de tokens."),
            Field("AI_MAX_USD", "Gasto máximo por análisis", "En USD. Vacío, 5."),
            Field("AI_SEARCH_MODEL", "Modelo que busca documentos",
                  "Solo con Claude. Vacío, Sonnet; «no» lo apaga.", advanced=True),
            Field("AI_SEARCH_PRICE_INPUT", "Precio de lo que lee al buscar",
                  "USD por millón de tokens.", advanced=True),
            Field("AI_SEARCH_PRICE_OUTPUT", "Precio de lo que escribe al buscar",
                  "USD por millón de tokens.", advanced=True),
        ), "AI_USER_EMAIL", "docs/agentes.md",
        group="ia", feature="Análisis con inteligencia artificial", where=AI_WHERE,
        price=AI_COST, tag="De pago",
    ),
    Service(
        "ibkr", "Interactive Brokers",
        "Para descargar tu cartera con el botón «Actualizar». Es de solo lectura.",
        (
            Field("FLEX_TOKEN", "Clave Flex", secret=True),
            Field("FLEX_QUERY_ID", "Número de consulta"),
        ), "FLEX_USER_EMAIL", "README.es.md",
        group="brokers", feature="Tu cartera de Interactive Brokers, al día",
        where="En la web de Interactive Brokers, con tu usuario, en «Reporting» y «Flex Queries». "
              "Allí creas la consulta y, en «Flex Web Service Configuration», la clave. Al crearla "
              "eliges cuándo caduca, un año como máximo.",
        price="Hace falta ser cliente. Su documentación no menciona ningún coste.",
        tag="Para clientes",
    ),
    Service(
        "degiro", "DeGiro",
        "Para traer tus operaciones, dividendos y precios con los archivos que descargas "
        "de su web.",
        (), group="brokers", feature="Tu cartera de DeGiro",
        where="En la web de DeGiro, con tu usuario. DeGiro no permite conectar la cuenta.",
        price="Es gratis.", tag="Gratis", page="/importar#degiro",
    ),
    Service(
        "sec", "SEC de EE. UU.", "Para las noticias, los insiders y las cuentas publicadas.",
        (Field("SEC_CONTACT", "Correo de contacto",
               "La SEC lo recibe con cada consulta. Mejor uno que no sea el personal."),),
        guide="docs/fuentes-noticias.md",
        group="datos", feature="Noticias, insiders y cuentas publicadas en la SEC",
        where="No hay que registrarse. Basta con escribir un correo de contacto.",
        price="Es gratis.", tag="Gratis",
    ),
    Service(
        "canales", "Canales de noticias",
        "Titulares de Newsfile y Mining Weekly sobre las compañías.",
        (Field("NEWS_FEEDS", "Lectura de los canales",
               options=(("", "Encendida"), (wires.OFF, "Apagada"))),),
        guide="docs/fuentes-noticias.md",
        group="datos", feature="Titulares de agencias y de prensa",
        where="No hay que registrarse. Se leen los canales públicos enteros, iguales para todos, y "
              "las compañías se buscan en tu equipo.",
        price="Es gratis.", tag="Gratis",
    ),
    Service(
        "eodhd", "EODHD",
        "Precio de la acción en los análisis, y precio y dinero negociado en el screener.",
        (Field("EODHD_KEY", "Clave", secret=True),), guide="docs/agentes.md",
        group="datos", feature="Último cierre y dinero negociado de cada acción",
        where="Crea una cuenta en su web y copia la clave que aparece en tu panel.",
        price="Basta el plan gratuito, de uso personal: 20 consultas al día y un año de precios.",
        tag="Gratis", site="https://eodhd.com/",
    ),
    Service(
        "finnhub", "Finnhub", "Para «Mercado», «Ideas» y el screener.",
        (Field("FINNHUB_KEY", "Clave", secret=True),), "FINNHUB_USER_EMAIL", "docs/ideas.md",
        group="datos", feature="Precios de EE. UU. en directo",
        where="Crea una cuenta en su web y copia la clave que aparece en tu panel.",
        price="Basta el plan gratuito, de uso personal: 60 consultas por minuto.",
        tag="Gratis", site="https://finnhub.io/",
    ),
    Service(
        "youtube", "YouTube",
        "Vídeos sobre una compañía, en su ficha, cuando pulsas «Buscar vídeos».",
        (Field("YOUTUBE_KEY", "Clave de API",
               "En Google Cloud, limítala a «YouTube Data API v3».", secret=True),),
        guide="docs/videos.md",
        group="datos", feature="Análisis, entrevistas y pódcast de YouTube",
        where="En Google Cloud, con una cuenta de Google. Crea un proyecto, activa «YouTube Data "
              "API v3» y, en «Credenciales», crea una clave de API.",
        price="Es gratis. Google permite 100 consultas de búsqueda al día, y cada vez que buscas "
              "se gastan dos.",
        tag="Gratis",
    ),
)}


def services() -> list[Service]:
    return [*SERVICES.values(), *(another(slot) for slot in ai.slots())]


def next_slot(session: Session) -> str | None:
    """El número de la siguiente IA, o None si no caben más.

    No repite ninguno, ni siquiera de una quitada: un análisis guarda el de la IA que lo hizo, y al
    actualizarlo iría a otra sin decirlo. Por eso cuentan también los de los análisis.
    """
    if len(ai.slots()) >= MOST_AIS:
        return None
    wanted = Analysis.steps["ia"].as_string()
    past = session.scalars(select(wanted).where(wanted.is_not(None)).distinct())
    used = [int(x) for x in {*ai.used_slots(), *past} if x and re.fullmatch(ai.SLOT, x)]
    slot = str(max([1, *used]) + 1)
    return slot if re.fullmatch(ai.SLOT, slot) else None


def find(session: Session, key: str) -> Service | None:
    """La conexión con ese nombre, incluida la IA que se está añadiendo."""
    if key in SERVICES:
        return SERVICES[key]
    slot = key.removeprefix("ia")
    if key == f"ia{slot}" and (slot in ai.slots() or slot == next_slot(session)):
        return another(slot)
    return None


def mark(service: Service) -> str:
    """Qué distintivo de `MARKS` lleva: en una IA, el de su proveedor."""
    if service.group != "ia":
        return service.key
    provider = keys.get(f"AI{service.slot}_PROVIDER").lower()
    return provider if provider in ai.PROVIDERS else "ia"


def manages(session: Session, user: User) -> bool:
    first = select(func.min(User.id))
    if config.own_computer():  # el invitado puede haber entrado antes de que haya cuenta
        first = first.where(User.email != config.GUEST)
    return user.id == session.scalar(first)


def other_email(user: User, service: str) -> bool:
    """La conexión está puesta, pero con un correo que no es el de este usuario."""
    return _other_email(user, SERVICES[service])


def _other_email(user: User, s: Service) -> bool:
    return bool(keys.get(s.fields[0].name)) and keys.get(s.owner).lower() != user.email


def change(service: Service, typed: Mapping[str, str], user: User) -> dict[str, str]:
    """Lo que quedaría guardado con lo escrito. Una clave en blanco conserva la que hubiera.

    Se guarda la conexión entera, también lo que venía de `.env`, y a nombre de este usuario.
    """
    values: dict[str, str] = {}
    if service.slot and service.slot not in ai.slots() and not typed.get(service.fields[0].name):
        raise ConnectionProblem("Elige un proveedor.")
    for f in service.fields:
        value = typed.get(f.name, "").strip()
        if len(value) > MAX_LENGTH or not value.isprintable():
            raise ConnectionProblem(f"{f.label}: no parece un valor correcto.")
        if f.secret and (not value.isascii() or " " in value):
            raise ConnectionProblem(f"{f.label}: tiene espacios o letras que una clave no lleva.")
        if f.secret and not value and not typed.get(f"borrar_{f.name}"):
            value = keys.get(f.name)
        values[f.name] = value
    if service.owner:
        values[service.owner] = user.email
    _check(service, values, typed, user)
    return values


def _check(
    service: Service, values: dict[str, str], typed: Mapping[str, str], user: User
) -> None:
    slot = service.slot
    if service.group == "ia" and values[f"AI{slot}_PROVIDER"]:
        url, secret = f"AI{slot}_URL", f"AI{slot}_KEY"
        # Sin esto, quien entrara en la sesión podría mandar la clave guardada a su propia web.
        moved = ai.origin(values[url]) != ai.origin(keys.get(url))
        if moved and values[secret] and not typed.get(secret, "").strip():
            raise ConnectionProblem(
                "Has cambiado la dirección. Escribe también la clave de ese proveedor: la "
                "guardada no se envía a otro sitio."
            )

        def read(name: str) -> str:
            # De las otras IA hace falta también la dirección y la clave de la principal.
            return values.get(name, keys.get(name) if slot else "")

        try:
            settings = ai.settings_for(user, read, slot)
            if settings and not slot:
                ai.searcher(settings, read)
        except ai.AIError as exc:
            raise ConnectionProblem(str(exc)) from exc
    key = service.key
    if key == "ibkr" and bool(values["FLEX_TOKEN"]) != bool(values["FLEX_QUERY_ID"]):
        raise ConnectionProblem("Hacen falta las dos cosas: la clave Flex y el número de consulta.")
    if key == "ibkr" and values["FLEX_QUERY_ID"] and not values["FLEX_QUERY_ID"].isdecimal():
        raise ConnectionProblem("El número de consulta solo lleva cifras.")
    if key == "sec" and values["SEC_CONTACT"] and not sec.valid_contact(values["SEC_CONTACT"]):
        raise ConnectionProblem("El contacto de la SEC debe ser un correo.")


def _state(service: Service, user: User) -> tuple[bool, str]:
    """Si funciona y, si no, qué falta. Vacío: nadie la ha encendido."""
    if service.page:
        return False, ""
    if service.group == "ia":
        if _other_email(user, service):
            return False, OTHER_EMAIL
        try:
            return ai.settings_for(user, slot=service.slot) is not None, ""
        except ai.AIError as exc:
            return False, str(exc)
    if service.key == "ibkr":
        token, query = keys.get("FLEX_TOKEN"), keys.get("FLEX_QUERY_ID")
        if bool(token) != bool(query):
            return False, "Falta la clave Flex." if query else "Falta el número de consulta."
        if token and other_email(user, "ibkr"):
            return False, OTHER_EMAIL
        return refresh.configured_for(user), ""
    if service.key == "sec":
        value = keys.get("SEC_CONTACT")
        return bool(sec.contact()), "El contacto no es un correo." if value and not (
            sec.contact()) else ""
    if service.key == "canales":
        return wires.configured(), ""
    if service.key == "finnhub":
        off = prices.off(user)
        return off is None, OTHER_EMAIL if off == "correo" else ""
    return bool(keys.get(service.fields[0].name)), ""


def on(key: str, user: User) -> bool:
    return _state(SERVICES[key], user)[0]


def offer(session: Session, user: User, key: str) -> dict[str, Any]:
    """Para invitar a encenderla. Quien no administra las claves no sabe si hay algo puesto."""
    manager = manages(session, user)
    service = SERVICES[key]
    return {
        "service": service, "manages": manager, "mark": mark(service) if manager else key,
        "problem": _state(service, user)[1] if manager else "",
    }


OTHER_EMAIL = (
    "Está configurada con un correo distinto del que usas para entrar, y por eso no funciona. "
    "Pulsa «Guardar» para ponerla a tu nombre."
)


def overview(user: User) -> list[dict[str, Any]]:
    """Lo que enseña Ajustes. De las claves solo dice si las hay."""
    return [describe(s, user) for s in services()]


def describe(s: Service, user: User) -> dict[str, Any]:
    stored = keys.saved()
    on, problem = _state(s, user)
    name = s.title
    if s.key == "ia" and on:
        name = ai.model_name(keys.get("AI_MODEL"))
    return {
        "service": s, "name": name, "mark": mark(s), "on": on, "problem": problem,
        "here": any(n in stored for n in s.names),
        "env": any(keys.from_env(n) for n in s.names),
        "filled": {f.name for f in s.fields if f.secret and keys.get(f.name)},
        "values": {f.name: keys.get(f.name) for f in s.fields if not f.secret},
    }
