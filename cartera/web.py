"""Aplicación web. Todas las consultas filtran por el usuario que ha iniciado sesión."""

import json
import logging
import time
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qsl, quote, urlencode, urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from markupsafe import Markup, escape
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, object_session
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import (
    agents,
    ai,
    alerts,
    assistant,
    australia,
    auth,
    bourses,
    brief,
    chapters,
    closes,
    companies,
    config,
    connections,
    contrast,
    coordinates,
    copies,
    criteria,
    degiro,
    findings,
    flex,
    fx,
    gather,
    handbook,
    i18n,
    ideas,
    importing,
    keys,
    links,
    live,
    local,
    locate,
    manual,
    market,
    metals,
    mine,
    notes,
    panel,
    places,
    portfolio,
    prices,
    quotes,
    refresh,
    remarks,
    report,
    report_company,
    screener,
    sec,
    stream,
    studies,
    symbols,
    tabs,
    tax,
    tax_report,
    tax_zones,
    technical,
    tickers,
    usage,
    valuation,
    venues,
    versus,
    videos,
    watch,
    wires,
)
from . import sources as papers
from .db import describe, get_session
from .models import (
    ENTRY_KINDS,
    Account,
    Alert,
    AlertRule,
    Analysis,
    AnalysisSource,
    CompanyPrice,
    Entry,
    IdeaSearch,
    Instrument,
    NoteReview,
    Screen,
    SecFiling,
    User,
    Video,
    Watch,
    Watchlist,
)

HERE = Path(__file__).parent
TIMEZONE = ZoneInfo("Europe/Madrid")
MAX_UPLOAD = 20 * 1024 * 1024
MAX_FILES = 10
EXAMPLE = HERE / "data" / "ejemplo_analisis.json"
# Divisas de las bolsas que cubre la aplicación.
SHARE_CURRENCIES = ("CAD", "USD", "AUD", "GBP")
# Lo que se puede extraer, y lo que no es una compañía con proyectos, como un fondo.
PRODUCTS = [*companies.METALS, *companies.FUELS]
METALS = [*PRODUCTS, *companies.NOT_A_COMPANY]
STAGES = [*companies.STAGES, companies.NOT_APPLICABLE]

# Pasos en los que se reparte el consumo de la IA.
STEP_NAMES = {
    usage.SEARCH: "Buscar documentos", usage.READING: "Leer documentos",
    **{r.key: r.name for r in (
        *agents.ROLES, agents.DRILLS, agents.PROSPECTS, agents.COMPANY, agents.VENTURE)},
    usage.FRONT: "Portada del informe",
    usage.TRANSLATION: "Traducir el informe", usage.NOTE: "Notas de prensa",
    usage.HELP: "Preguntas al asistente", usage.PLACE: "Completar proyectos",
    usage.OLD: "Sin reparto por pasos",
}

log = logging.getLogger(__name__)
templates = Jinja2Templates(HERE / "templates")
renderers = {i18n.SOURCE: templates} | {
    code: Jinja2Templates(env=i18n.translated(templates.env, code))
    for code in i18n.LANGUAGES if code != i18n.SOURCE
}


def spanish(value: Decimal | None, decimals: int = 2) -> str:
    if value is None:
        return "—"
    return f"{value:,.{decimals}f}".translate(str.maketrans(",.", ".,"))


def number(value: Decimal | None, decimals: int = 2) -> str:
    """En el idioma de la pantalla. `spanish` queda para las frases, que se traducen después."""
    return i18n.number(spanish(value, decimals))


def quantity(value: Decimal) -> str:
    return i18n.number(spanish(value, 4).rstrip("0").rstrip(","))


def plain(value: Decimal) -> str:
    """Para rellenar formularios: sin separador de miles, que al leerlo sería ambiguo."""
    return i18n.number(spanish(value, 4).rstrip("0").rstrip(",").replace(".", ""))


HIDE_COOKIE = "importes"
MASK = "***"
THEME_COOKIE = "tema"
THEMES = {"oscuro": "Oscuro", "claro": "Claro", "rock": "Rock", "sistema": "Como el sistema"}


def hides(request: Request) -> bool:
    return request.cookies.get(HIDE_COOKIE) == "ocultos"


def theme(request: Request) -> str:
    chosen = request.cookies.get(THEME_COOKIE, "")
    return chosen if chosen in THEMES else "oscuro"


# Los importes de la cartera pasan por estos filtros, que los tapan antes de que salgan de aquí.
@pass_context
def money(context, value: Decimal | None, decimals: int = 2) -> str:
    return MASK if context["hidden"] else number(value, decimals).replace("-", "−")


@pass_context
def signed_money(context, value: Decimal | None, decimals: int = 0) -> str:
    return MASK if context["hidden"] else templates.env.filters["signed"](value, decimals)


@pass_context
def units(context, value: Decimal) -> str:
    return MASK if context["hidden"] else quantity(value).replace("-", "−")


templates.env.filters.update(money=money, signed_money=signed_money, units=units)
templates.env.filters.update(num=number, qty=quantity, plain=plain, tr=i18n.tr)
# Una acción de céntimos necesita más decimales.
templates.env.filters["price"] = lambda v: number(v, 2) if v >= 1 else quantity(v)
templates.env.filters["pct"] = lambda v: (
    "—" if v is None else i18n.percent(number(v * 100, 1)).replace("-", "−")
)
templates.env.filters["share"] = lambda v: i18n.percent(number(v * 100, 0))
templates.env.filters["signed"] = lambda v, n=0: (
    "—" if v is None else ("+" if v > 0 else "") + number(v, n).replace("-", "−")
)


def move(value: float | Decimal | None, points: bool = False) -> str:
    """Una variación: en porcentaje o, en los tipos de interés, en puntos."""
    if value is None:
        return "—"
    size = Decimal(value) if points else Decimal(value) * 100
    text = ("+" if size > 0 else "") + number(size, 2 if points else 1).replace("-", "−")
    return f"{text} {i18n.tr('puntos')}" if points else i18n.percent(text)


templates.env.filters["move"] = move
templates.env.filters["tone"] = lambda v: "" if not v else "up" if v > 0 else "down"
templates.env.filters["day"] = lambda v: i18n.day(v) if v else "—"
templates.env.filters["isoday"] = lambda v: i18n.day(date.fromisoformat(v))
templates.env.filters["moment"] = lambda v: i18n.moment(v.astimezone(TIMEZONE))


def ago(value: datetime | None, now: datetime | None = None) -> str:
    """La hora de una operación, dicha para saber de un vistazo si es de ahora."""
    if value is None:
        return "—"
    now = now or datetime.now(UTC)
    minutes = int((now - value).total_seconds() // 60)
    if minutes < 1:
        return i18n.tr("ahora mismo")
    if minutes < 60:
        return i18n.tr(f"hace {minutes} min")
    local = value.astimezone(TIMEZONE)
    if local.date() == now.astimezone(TIMEZONE).date():
        return i18n.tr(f"hoy a las {local:%H:%M}")
    return i18n.tr(f"el {local:%d/%m/%Y} a las {local:%H:%M}")


def live_text(found: CompanyPrice) -> dict[str, str]:
    """Una cotización lista para enseñar, igual al abrir la página que al actualizarse sola."""
    change = found.change
    return {
        "precio": f"{number(found.price, 2 if found.price >= 1 else 3)} {found.currency}",
        "cambio": move(change),
        "tono": "" if not change else "up" if change > 0 else "down",
        "hora": ago(found.at) if found.at else i18n.day(found.day),
    }


templates.env.filters["ago"] = ago
templates.env.filters["dec"] = Decimal
templates.env.filters["clock"] = videos.clock
templates.env.globals["marks"] = connections.MARKS
templates.env.filters["model"] = ai.model_name
templates.env.filters["company"] = versus.title


def millions(value: Decimal | None) -> str:
    if value is None:
        return "—"
    size = value / 1_000_000
    return number(size, 0 if abs(size) >= 10 else 1).replace("-", "−")


templates.env.filters["millions"] = millions


def thousands(value: Decimal | None) -> str:
    if value is None:
        return "—"
    size = value / 1_000
    return number(size, 0 if size >= 10 else 1)


templates.env.filters["thousands"] = thousands
templates.env.globals["zip"] = zip
templates.env.globals.update(
    kinds=ENTRY_KINDS, metals=METALS, stages=STAGES, classes=manual.ASSET_CLASSES,
    number=report.number, amount=report.amount, day=report.day,
    lines=report.lines, gas_now=report.gas_now, metal=report.metal,
    languages=brief.LANGUAGES, columns=manual.COLUMNS,
    tell=alerts.tell, on_x=links.x, unusual_volume=links.UNUSUAL_VOLUME,
    on_youtube=links.youtube, youtube_terms=links.YOUTUBE_TERMS,
    google_privacy=links.GOOGLE_PRIVACY,
    interface=i18n.LANGUAGES, language=i18n.language, script=i18n.script,
    ticker=tickers.own, topics=sec.topics, original=sec.original, codes=sec.CODES,
)


class LoginRequired(Exception):
    pass


def current_user(request: Request, session: Session = Depends(get_session)) -> User:
    user = session.get(User, request.session.get("user_id") or 0)
    if user is None:
        raise LoginRequired
    local.check(user, request.method, request.url.path)
    return user


def help_at(path: str) -> str:
    """El apartado de la ayuda que explica esa pantalla."""
    name = assistant.screen(path)
    return next((handbook.key_of(url) for url, x in assistant.SCREENS.items() if x == name), "")


_failures: dict[str, list[float]] = defaultdict(list)


def wrong_password(email: str, user: User | None, password: str, message: str) -> str | None:
    """Comprueba la contraseña, con un límite de fallos por correo. Devuelve el error, si lo hay."""
    now = time.monotonic()
    recent = [t for t in _failures[email] if now - t < 900]
    _failures[email] = recent
    if len(recent) >= 10:
        return "Demasiados intentos. Espera 15 minutos."
    valid = auth.check_password(password, user.password_hash if user else auth.DUMMY_HASH)
    if user is None or not valid:
        recent.append(now)
        return message
    _failures.pop(email, None)
    return None


def create_app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.middleware("http")
    async def protect(request: Request, call_next):
        i18n.use(request.session.get("language") or i18n.preferred(
            request.headers.get("accept-language", "")
        ))
        if request.method not in ("GET", "HEAD"):
            origin = urlsplit(request.headers.get("origin", "")).netloc
            if origin != request.headers.get("host"):
                return PlainTextResponse(i18n.tr("Origen no permitido"), status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        # Los archivos fijos no llevan datos: el navegador los guarda y solo pregunta si cambiaron.
        fixed = request.url.path.startswith("/static/")
        response.headers.setdefault("Cache-Control", "no-cache" if fixed else "no-store")
        if config.https_only():
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    app.add_middleware(
        SessionMiddleware, secret_key=config.session_secret(), https_only=config.https_only(),
        same_site="lax", max_age=7 * 24 * 3600,
    )

    # Rechaza otros dominios aunque apunten a este equipo (DNS rebinding).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.allowed_hosts())

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> Response:
        log.error("Error de base de datos: %s", describe(exc))
        text = f"No se ha guardado nada. Error de base de datos: {describe(exc)}."
        return PlainTextResponse(i18n.tr(text), status_code=500)

    @app.exception_handler(LoginRequired)
    async def to_login(request: Request, exc: LoginRequired) -> Response:
        return RedirectResponse("/bienvenida" if request.url.path == "/" else "/entrar", 303)

    @app.exception_handler(local.GuestOnly)
    async def guest_stays_out(request: Request, exc: local.GuestOnly) -> Response:
        message = "Estás de invitado: puedes mirarlo todo, pero para guardar o conectar algo " \
            "necesitas tu cuenta."
        return back(request, "/", message, False)

    def page(request: Request, name: str, **context) -> HTMLResponse:
        flash = request.session.pop("flash", None)
        user = context.get("user")
        if user and (session := object_session(user)):
            context["guest"] = local.is_guest(user)
            context["unread"] = alerts.unread(session, user)
            context["tabs"] = tabs.menu(user)
            context["help_at"] = help_at(request.url.path)
            context["talks"] = bool(chat_ais(user)[0])
            context["offer"] = partial(connections.offer, session, user)
            context["tickers"] = tickers.Tickers(session, user)
            context["watchlists"] = partial(watch.lists, session, user)
        return renderers[i18n.language()].TemplateResponse(
            request, name, {
                "flash": flash, "hidden": hides(request), "theme": theme(request),
                "themes": THEMES, **context,
            }
        )

    def came_from(request: Request) -> str:
        """La pantalla de la aplicación desde la que se envió el formulario, con sus filtros."""
        origin = urlsplit(request.headers.get("referer", ""))
        if origin.netloc != request.headers.get("host"):
            return ""
        return "/" + origin.path.lstrip("/") + ("?" + origin.query if origin.query else "")

    def back(request: Request, to: str, message: str, ok: bool = True) -> Response:
        request.session["flash"] = {"text": message[:600], "ok": ok}
        return RedirectResponse(to, 303)

    def own_account(session: Session, user: User, account_id: int) -> Account:
        account = session.get(Account, account_id)
        if account is None or account.user_id != user.id:
            raise HTTPException(404)
        return account

    def own_instrument(session: Session, user: User, instrument_id: int) -> Instrument:
        instrument = session.get(Instrument, instrument_id)
        if instrument is None or instrument.user_id != user.id:
            raise HTTPException(404)
        return instrument

    def own_entry(session: Session, user: User, entry_id: int) -> Entry:
        entry = session.get(Entry, entry_id)
        if entry is None or entry.account.user_id != user.id:
            raise HTTPException(404)
        return entry

    def own_analysis(session: Session, user: User, analysis_id: int) -> Analysis:
        analysis = session.get(Analysis, analysis_id)
        if analysis is None or analysis.user_id != user.id:
            raise HTTPException(404)
        return analysis

    def own_watch(session: Session, user: User, watch_id: int) -> Watch:
        found = session.get(Watch, watch_id)
        if found is None or found.user_id != user.id:
            raise HTTPException(404)
        return found

    def own_video(session: Session, user: User, video_id: int) -> Video:
        found = session.get(Video, video_id)
        if found is None or found.user_id != user.id:
            raise HTTPException(404)
        return found

    def own_list(session: Session, user: User, list_id: int) -> Watchlist:
        found = session.get(Watchlist, list_id)
        if found is None or found.user_id != user.id:
            raise HTTPException(404)
        return found

    def own_alert(session: Session, user: User, alert_id: int) -> Alert:
        found = session.get(Alert, alert_id)
        if found is None or found.user_id != user.id:
            raise HTTPException(404)
        return found

    def own_rule(session: Session, user: User, rule_id: int) -> AlertRule:
        found = session.get(AlertRule, rule_id)
        if found is None or found.user_id != user.id:
            raise HTTPException(404)
        return found

    def sec_data(session: Session, key: str) -> dict:
        return {
            "sec": sec.status(session), "covered": sec.covered(session, key),
            "news": wires.together(sec.news(session, [key]), wires.notes(session, [key]), 10),
            "trades": sec.trades(session, [key]), "wires": wires.configured(),
        }

    def keys_of(instrument: Instrument, profile: companies.Profile) -> set[str]:
        """Todas las claves con las que se ha podido guardar algo de ese valor."""
        return {profile.key, companies.own_key(instrument), companies.free_key(
            companies.market(instrument) or "", instrument.symbol)}

    def video_shelf(
        request: Request, session: Session, user: User, known: Collection[str], name: str,
        listings: Sequence[tuple[str, str]], key: str, instrument: Instrument | None = None,
    ) -> videos.Shelf | None:
        if not videos.configured():
            return None
        params = request.query_params
        traded = tickers.Tickers(session, user).traded(listings, instrument)
        return videos.shelf(
            session, user, known, videos.suggestion(name, traded, companies.is_miner(key)),
            params.get("videos", ""), bool(params.get("favoritos")),
        )

    def find_videos(
        request: Request, session: Session, user: User, key: str, known: Collection[str],
        text: str, to: str,
    ) -> Response:
        """Busca y vuelve a la ficha, que dice si ha ido bien."""
        if not videos.configured():
            raise HTTPException(404)
        if not (wanted := videos.clean(text)):
            return back(request, f"{to}#videos", "Escribe qué vídeos quieres buscar.", False)
        videos.search(session, user, key, known, wanted)
        return RedirectResponse(f"{to}#videos", 303)

    def company_page(
        request: Request, session: Session, user: User, key: str, profile: companies.Profile,
        name: str, listings: Sequence[tuple[str, str]], followed: Watch | None,
        row: screener.Row | None = None,
    ) -> Response:
        """Ficha de una compañía que no está en cartera."""
        if row is None and profile.company:
            row = screener.one(session, user, profile.key, date.today())
        return page(
            request, "seguida.html", user=user, key=key, title=name, profile=profile, row=row,
            listings=listings,
            watch=followed, track=companies.TRACK,
            past=studies.history(session, user, {key}, name),
            sec_data=sec_data(session, profile.key),
            australian=(sheet := australia.about(name, listings)),
            spots=places.payload(
                profile, sheet, places.studied(session, user).get(key), bool(followed)),
            links=links.official(name, listings) + links.ceo(listings)
            + [links.x(name, listings)],
            shelf=video_shelf(
                request, session, user, {key, profile.key}, name, listings, profile.key
            ) if followed else None,
        )

    def user_accounts(session: Session, user: User, kind: str | None = None) -> list[Account]:
        query = select(Account).where(Account.user_id == user.id).order_by(Account.name)
        return list(session.scalars(query.where(Account.kind == kind) if kind else query))

    def user_instruments(session: Session, user: User) -> list[Instrument]:
        return list(
            session.scalars(
                select(Instrument)
                .where(Instrument.user_id == user.id)
                .order_by(Instrument.symbol)
            )
        )

    @app.get("/salud")
    def health(session: Session = Depends(get_session)) -> dict:
        session.execute(text("select 1"))
        return {"ok": True}

    @app.get("/bienvenida")
    def welcome(request: Request):
        """La presentación. Se ve sin entrar, así que no lee ningún dato."""
        return page(request, "bienvenida.html")

    @app.get("/entrar")
    def login_form(request: Request, session: Session = Depends(get_session)):
        first = config.own_computer() and not local.has_owner(session)
        return page(request, "login.html", first=first, own=config.own_computer())

    def enter(request: Request, user: User) -> Response:
        request.session.clear()
        request.session["user_id"] = user.id
        request.session["language"] = user.interface
        return RedirectResponse("/", 303)

    @app.post("/cuenta")
    def create_account(
        request: Request, email: str = Form(max_length=254), password: str = Form(max_length=200),
        again: str = Form(max_length=200), session: Session = Depends(get_session),
    ):
        """La primera cuenta, en el propio ordenador."""
        if not config.own_computer():
            raise HTTPException(404)
        try:
            user = local.create_owner(session, email, password, again, i18n.language())
        except local.AccountError as exc:
            return back(request, "/entrar", str(exc), False)
        return enter(request, user)

    @app.post("/invitado")
    def enter_as_guest(request: Request, session: Session = Depends(get_session)):
        """Una cartera inventada para mirar la aplicación."""
        if not config.own_computer():
            raise HTTPException(404)
        return enter(request, local.guest(session, i18n.language()))

    @app.post("/entrar")
    def login(
        request: Request, email: str = Form(max_length=254), password: str = Form(max_length=200),
        session: Session = Depends(get_session),
    ):
        email = email.strip().lower()
        user = session.scalar(select(User).where(User.email == email))
        error = wrong_password(email, user, password, "Correo o contraseña incorrectos.")
        if user is None or error:
            return back(request, "/entrar", error or "", False)
        return enter(request, user)

    @app.post("/salir")
    def logout(request: Request):
        request.session.clear()
        request.session["language"] = i18n.language()  # la pantalla de entrada no cambia
        return RedirectResponse("/entrar", 303)

    def remember(request: Request, cookie: str, value: str) -> Response:
        """Guarda una preferencia del navegador, sin datos personales, y vuelve a donde estaba."""
        response = RedirectResponse(came_from(request) or "/", 303)
        response.set_cookie(
            cookie, value, max_age=365 * 24 * 3600, httponly=True, samesite="lax",
            secure=config.https_only(),
        )
        return response

    @app.post("/importes")
    def hide_amounts(
        request: Request, ocultar: bool = Form(), user: User = Depends(current_user),
    ):
        """Tapa o muestra los importes en este navegador y vuelve a la misma pantalla."""
        return remember(request, HIDE_COOKIE, "ocultos" if ocultar else "visibles")

    @app.post("/tema")
    def choose_theme(
        request: Request, tema: str = Form(max_length=10), user: User = Depends(current_user),
    ):
        """Cambia los colores en este navegador y vuelve a la misma pantalla."""
        if tema not in THEMES:
            raise HTTPException(400)
        return remember(request, THEME_COOKIE, tema)

    @app.get("/")
    def home(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        data = portfolio.build(session, user, date.today())
        book = panel.Book(session, user)
        history, held = panel.build(book, data), panel.positions(data)
        followed = watch.build(session, user, {x.instrument.id for x in held})
        read = places.studied(session, user)
        projects = {
            x.instrument.id: places.payload(
                profile, australia.about(profile.company.name, profile.company.listings)
                if profile.company and "Australia" in profile.countries else None,
                read.get(profile.key),
            ) for x in held if (profile := x.rows[0].profile)
        }
        return page(
            request, "cartera.html", user=user, p=data, r=refresh.status(session, user),
            held=held, history=history,
            chart=panel.payload(book, history, data, held, hides(request), projects),
            totals={m.instrument.id: m.amount for m in history.periods[panel.ALL].moves}
            if history.periods else {},
            followed=(watched := [f for f in followed if not f.held]),
            rows=followed_rows(session, user, watched),
            alerts=alerts.new(session, user), live=live_quotes(session, user),
        )

    @app.get("/compania/{instrument_id}")
    def company(
        request: Request, instrument_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        instrument = own_instrument(session, user, instrument_id)
        today = date.today()
        data = portfolio.build(session, user, today)
        held = panel.positions(data)
        position = next((x for x in held if x.instrument.id == instrument.id), None)
        book = panel.Book(session, user)
        profile = companies.profile(instrument, companies.edits(session, user))
        return page(
            request, "compania.html", user=user, i=instrument, x=position, held=held,
            profile=profile, metal_names=companies.label(instrument, profile, "metal").names,
            prices=book.series(instrument.id)[-2:],
            result=panel.breakdown(book, instrument, today),
            entries=sorted(
                book.of(instrument.id), key=lambda e: (e.trade_date, e.id), reverse=True
            ),
            chart=panel.company_payload(
                book, instrument, position.average if position else None, hides(request)
            ),
            track=companies.TRACK, watch=watch.find(session, user, instrument, profile),
            reading=technical.read(market.prices(book, instrument))
            if instrument.asset_class == "STK" else None,
            past=studies.history(
                session, user,
                keys_of(instrument, profile),
                profile.company.name if profile.company else instrument.name or instrument.symbol,
            ),
            sec_data=sec_data(session, profile.key) if profile.company else None,
            row=screener.one(session, user, profile.key, today) if profile.company else None,
            live=live_quotes(session, user).get(profile.key) if profile.company else None,
            australian=(sheet := australia.about(
                profile.company.name if profile.company else instrument.name,
                profile.company.listings if profile.company
                else [(companies.market(instrument) or "", instrument.symbol)],
            ) if instrument.asset_class == "STK" else None),
            spots=places.payload(
                profile, sheet, places.studied(session, user).get(profile.key),
                instrument.asset_class == "STK",
            ),
            links=links.official(
                name := profile.company.name if profile.company
                else instrument.name or instrument.symbol,
                listings := profile.company.listings if profile.company
                else [(companies.market(instrument) or "", instrument.symbol)],
            ) + links.ceo(listings) + [links.x(name, listings)]
            if instrument.asset_class == "STK" else [],
            shelf=video_shelf(
                request, session, user, keys_of(instrument, profile), name, listings, profile.key,
                instrument,
            ) if instrument.asset_class == "STK" else None,
        )

    @app.post("/compania/{instrument_id}/videos")
    def instrument_videos(
        request: Request, instrument_id: int, texto: str = Form("", max_length=300),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        instrument = own_instrument(session, user, instrument_id)
        profile = companies.profile(instrument, companies.edits(session, user))
        return find_videos(
            request, session, user, profile.key, keys_of(instrument, profile), texto,
            f"/compania/{instrument.id}",
        )

    @app.post("/seguimiento/{watch_id}/videos")
    def followed_videos(
        request: Request, watch_id: int, texto: str = Form("", max_length=300),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        key = own_watch(session, user, watch_id).company_key
        return find_videos(request, session, user, key, {key}, texto, f"/seguimiento/{watch_id}")

    @app.get("/videos/{video_id}/miniatura")
    def video_picture(
        video_id: int, user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        body = videos.picture(session, own_video(session, user, video_id))
        if body is None:
            raise HTTPException(404)
        return Response(body, media_type="image/jpeg", headers={
            "Cache-Control": "private,max-age=86400",
        })

    @app.post("/videos/{video_id}/favorito")
    def favorite_video(
        request: Request, video_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        video = own_video(session, user, video_id)
        video.favorite = not video.favorite
        session.commit()
        return RedirectResponse(f"{came_from(request) or '/seguimiento'}#videos", 303)

    @app.post("/compania/{instrument_id}/seguir")
    def follow_instrument(
        request: Request, instrument_id: int, cartera: int | None = Form(None),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        instrument = own_instrument(session, user, instrument_id)
        into = own_list(session, user, cartera) if cartera else None
        profile = companies.profile(instrument, companies.edits(session, user))
        name = profile.company.name if profile.company else instrument.name or instrument.symbol
        if watch.find(session, user, instrument, profile) is None:
            watch.add(
                session, user, profile.key, name, instrument.symbol,
                companies.market(instrument) or "", into,
            )
            session.commit()
        return back(request, f"/compania/{instrument.id}", f"Ahora sigues a {name}.")

    def own_names(session: Session, user: User, items: list[watch.Followed]) -> dict[str, str]:
        """Compañías del catálogo que el usuario tiene hoy o sigue."""
        edits = companies.edits(session, user)
        held = {
            r.instrument.id: r.instrument
            for r in portfolio.build(session, user, date.today()).rows
        }
        found = [companies.profile(i, edits).company for i in held.values()]
        found += [f.profile.company for f in items]
        return {c.key: c.name for c in found if c}

    def live_quotes(session: Session, user: User) -> dict[str, dict[str, str]]:
        """Todas las cotizaciones recientes, las mire quien las mire."""
        if not prices.allowed(user):
            return {}
        return {k: live_text(p) for k, p in prices.recent(session, date.today()).items()}

    def followed_by(session: Session, user: User) -> list[watch.Followed]:
        return watch.build(session, user, held_ids(session, user))

    def followed_rows(
        session: Session, user: User, items: list[watch.Followed]
    ) -> dict[str, screener.Row]:
        """Las cifras del screener de las que están en el catálogo."""
        keys = {f.profile.company.key for f in items if f.profile.company}
        if not keys:
            return {}
        return {r.key: r for r in screener.build(session, user, date.today(), keys)}

    @app.get("/seguimiento")
    def following(
        request: Request, buscar: str = Query("", max_length=80),
        cartera: int | None = Query(None),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        chosen = own_list(session, user, cartera) if cartera is not None else None
        everything = items = followed_by(session, user)
        if chosen:
            items = [f for f in everything if chosen in f.watch.lists]
            names = {c.key: c.name for f in items if (c := f.profile.company)}
        else:
            names = own_names(session, user, items)
        return page(
            request, "seguimiento.html", names=names, sec=sec.status(session),
            news=wires.together(
                sec.news(session, names, 20), wires.notes(session, names, 20), 20
            ),
            wires=wires.status(session),
            trades=sec.trades(session, names, 20, market_only=True),
            user=user, items=items, rows=followed_rows(session, user, items),
            text=buscar.strip(),
            results=watch.search(buscar, companies.edits(session, user)),
            following={k for f in items for k in (f.watch.company_key, f.profile.key)},
            chosen=chosen, lists=watch.lists(session, user), followed=len(everything),
            sizes=Counter(x.id for f in everything for x in f.watch.lists),
            markets=watch.MARKETS, total=len(companies.catalog()),
        )

    @app.post("/seguimiento")
    def follow(
        request: Request, clave: str = Form("", max_length=80),
        nombre: str = Form("", max_length=200), simbolo: str = Form("", max_length=40),
        mercado: str = Form("", max_length=2), volver: str = Form("", max_length=10),
        cartera: int | None = Form(None),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        into = own_list(session, user, cartera) if cartera else None
        here = list_url(into)
        if clave:
            company = companies.catalog().get(clave)
            if company is None:
                raise HTTPException(400)
        else:
            nombre, simbolo = nombre.strip(), companies.ticker(simbolo)
            if mercado not in watch.MARKETS:
                raise HTTPException(400)
            if not nombre or not simbolo:
                return back(request, here, "Faltan el nombre o el símbolo.", False)
            company = companies.listed(mercado, simbolo)
        if company:
            nombre, (mercado, simbolo) = company.name, company.listings[0]
        key = company.key if company else companies.free_key(mercado, simbolo)
        # Puede seguirse con la clave de un valor suyo.
        known = next((
            f.watch for f in followed_by(session, user)
            if key in (f.watch.company_key, f.profile.key)
        ), None)
        added = watch.add(session, user, key, nombre, simbolo, mercado, into, known)
        session.commit()
        if into and len(watch.lists(session, user)) > 1:
            text = (
                f"{nombre} está ahora en «{into.name}»." if added
                else f"{nombre} ya estaba en «{into.name}»."
            )
        else:
            text = f"Ahora sigues a {nombre}." if added else f"Ya seguías a {nombre}."
        return back(request, f"/ficha/{key}" if volver == "ficha" and company else here, text)

    def list_url(chosen: Watchlist | None) -> str:
        return f"/seguimiento?cartera={chosen.id}" if chosen else "/seguimiento"

    def list_name(
        session: Session, user: User, text: str, apart: Watchlist | None = None
    ) -> tuple[str, str]:
        """El nombre limpio y, si no vale, por qué."""
        name = " ".join(text.replace("\x00", "").split())
        if not name:
            return name, "Escribe un nombre para la cartera."
        if watch.taken(session, user, name, apart):
            return name, f"Ya tienes una cartera de seguimiento llamada «{name}»."
        return name, ""

    @app.post("/seguimiento/carteras")
    def new_list(
        request: Request, nombre: str = Form("", max_length=60),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        name, wrong = list_name(session, user, nombre)
        if wrong:
            return back(request, "/seguimiento", wrong, False)
        made = Watchlist(user_id=user.id, name=name)
        session.add(made)
        session.commit()
        return back(request, list_url(made), f"Cartera de seguimiento creada: {name}.")

    @app.post("/seguimiento/carteras/{list_id}/nombre")
    def rename_list(
        request: Request, list_id: int, nombre: str = Form("", max_length=60),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        found = own_list(session, user, list_id)
        name, wrong = list_name(session, user, nombre, found)
        if wrong:
            return back(request, list_url(found), wrong, False)
        found.name = name
        session.commit()
        return back(request, list_url(found), "Nombre guardado.")

    @app.post("/seguimiento/carteras/{list_id}/borrar")
    def delete_list(
        request: Request, list_id: int, dejar: bool = Form(False),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """Las que solo estaban en ella pasan a la primera, salvo que se pida dejar de seguirlas."""
        found = own_list(session, user, list_id)
        rest = [x for x in watch.lists(session, user) if x is not found]
        if not rest:
            return back(request, list_url(found), "Es tu única cartera de seguimiento.", False)
        name = found.name
        for w in list(found.watches):
            if not dejar and w.lists == [found]:
                w.lists.append(rest[0])
            watch.drop(session, w, found)
        session.flush()
        session.delete(found)
        session.commit()
        return back(request, "/seguimiento", f"Cartera de seguimiento borrada: {name}.")

    @app.post("/seguimiento/marcadas")
    def move_watches(
        request: Request, accion: Literal["copiar", "mover", "quitar"] = Form(),
        marcada: list[int] = Form([], max_length=2000), cartera: int | None = Form(None),
        destino: int | None = Form(None), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Añade a otra cartera, mueve o quita las compañías marcadas en la tabla."""
        here = own_list(session, user, cartera) if cartera else None
        to = own_list(session, user, destino) if destino and accion != "quitar" else None
        if (accion != "copiar" and here is None) or (accion != "quitar" and to is None):
            raise HTTPException(400)
        marked = [own_watch(session, user, x) for x in dict.fromkeys(marcada)]
        if not marked:
            return back(request, list_url(here), "Marca antes alguna compañía.", False)
        for w in marked:
            if to and to not in w.lists:
                w.lists.append(to)
            if here and here is not to and accion != "copiar":
                watch.drop(session, w, here)
        session.commit()
        text = (
            f"Compañías añadidas a «{to.name}»: {len(marked)}." if to and accion == "copiar"
            else f"Compañías movidas a «{to.name}»: {len(marked)}." if to
            else f"Compañías quitadas de esta cartera: {len(marked)}."
        )
        return back(request, list_url(here), text)

    @app.post("/seguimiento/{watch_id}/carteras")
    def choose_lists(
        request: Request, watch_id: int, cartera: list[int] = Form([], max_length=2000),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        found = own_watch(session, user, watch_id)
        chosen = [own_list(session, user, x) for x in dict.fromkeys(cartera)]
        if not chosen:
            return back(
                request, f"/seguimiento/{watch_id}",
                "Elige al menos una cartera, o pulsa «Dejar de seguir».", False,
            )
        found.lists = chosen
        session.commit()
        return back(request, f"/seguimiento/{watch_id}", "Carteras de seguimiento guardadas.")

    @app.get("/seguimiento/{watch_id}")
    def followed_company(
        request: Request, watch_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        own_watch(session, user, watch_id)
        found = next(f for f in followed_by(session, user) if f.watch.id == watch_id)
        if found.instrument is not None:
            return RedirectResponse(found.link, 303)
        return company_page(
            request, session, user, found.watch.company_key, found.profile, found.name,
            found.profile.company.listings if found.profile.company
            else [(found.watch.market, found.watch.symbol)], found.watch,
        )

    def found_companies(
        session: Session, user: User, text: str
    ) -> list[tuple[str, list[str], str, str]]:
        """Nombre, símbolos, dirección y clave de las que coinciden, del usuario o del catálogo."""
        out = []
        for x in studies.find([c for c in studies.choices(session, user) if c["k"]], text):
            key = x["k"]
            if key in companies.catalog():
                to = f"/ficha/{key}"
            elif own := studies.subject(session, user, key):
                held = next((k for k in own.keys if k.startswith("valor:")), None)
                to = f"/compania/{held.split(':')[1]}" if held else next(
                    (f"/seguimiento/{w.id}" for w in watch.watches(session, user)
                     if w.company_key in own.keys), "/seguimiento"
                )
            else:
                continue
            out.append((x["n"], x["t"], to, key))
        return out

    @app.get("/buscar")
    def find_company(
        q: str = Query("", max_length=80), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """El buscador de la cabecera sin JavaScript: la ficha, o el screener si hay varias."""
        found = found_companies(session, user, q.strip())
        sign = companies.ticker(q)
        exact = [to for _, signs, to, _ in found if sign in signs]
        if len(found) == 1 or len(exact) == 1:
            return RedirectResponse(exact[0] if len(exact) == 1 else found[0][2], 303)
        return RedirectResponse(f"/screener?{urlencode({'q': q.strip()})}", 303)

    @app.get("/buscar/lista")
    def find_companies(
        q: str = Query("", max_length=80), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ) -> list[dict[str, str]]:
        signs, catalog = tickers.Tickers(session, user), companies.catalog()
        return [
            {"nombre": name, "ir": to, "simbolos": signs.all(catalog[key].listings)
             if key in catalog else signs.of(key) or ", ".join(own)}
            for name, own, to, key in found_companies(session, user, q.strip())[:8]
        ]

    @app.get("/ficha/{key}")
    def catalog_company(
        request: Request, key: str, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Cualquier compañía del catálogo. Si se tiene o se sigue, abre su ficha de siempre."""
        company = companies.catalog().get(key)
        if company is None:
            raise HTTPException(404)
        row = screener.one(session, user, key, date.today())
        if row and not row.link.startswith("/ficha/"):
            return RedirectResponse(row.link, 303)
        return company_page(
            request, session, user, key, companies.known(key, companies.edits(session, user)),
            company.name, company.listings, None, row,
        )

    @app.post("/seguimiento/{watch_id}/nota")
    def watch_note(
        request: Request, watch_id: int, nota: str = Form("", max_length=2000),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        found = own_watch(session, user, watch_id)
        found.note = nota.replace("\x00", "").strip()
        session.commit()
        return back(request, f"/seguimiento/{watch_id}", "Nota guardada.")

    @app.post("/seguimiento/{watch_id}/quitar")
    def unfollow(
        request: Request, watch_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        found = own_watch(session, user, watch_id)
        session.delete(found)
        session.commit()
        return back(request, "/seguimiento", f"Has dejado de seguir a {found.name}.")

    def ideas_page(
        request: Request, user: User, session: Session, found: IdeaSearch | None
    ) -> Response:
        """Una búsqueda guardada, con lo que el usuario tiene o sigue hoy."""
        catalog = companies.catalog()
        shown = [*found.ideas, *found.apart] if found else []
        sheets = {
            x["key"]: links.official(x["name"], [(m, s) for m, s in x["listings"]]) for x in shown
        }
        canada = symbols.exchanges(
            session, "CA", {s for x in shown for m, s in x["listings"] if m == "CA"}
        )
        first = {x["key"]: x["listings"][0] for x in shown}
        yahoo = {k: links.yahoo(m, s, canada.get(s, ())) for k, (m, s) in first.items()}
        ceo = {x["key"]: links.ceo([(m, s) for m, s in x["listings"]]) for x in shown}
        off = prices.off(user)
        return page(
            request, "ideas.html", user=user, s=found, catalog=catalog,
            miners=sum(companies.is_miner(key) for key in catalog), official=sheets,
            yahoo=yahoo, ceo=ceo,
            own=own_names(session, user, followed_by(session, user)), enough=ideas.ENOUGH,
            history=list(session.scalars(
                select(IdeaSearch).where(IdeaSearch.user_id == user.id)
                .order_by(IdeaSearch.id.desc()).limit(50)
            )),
            search_metals=[m for m in companies.METALS if m not in companies.MADE],
            markets=watch.MARKETS, rules=ideas.RULES,
            per_metal=ideas.PER_METAL, insider_days=ideas.INSIDER_DAYS, news_days=ideas.NEWS_DAYS,
            old_cash=ideas.OLD_CASH, dilution=int(ideas.DILUTION * 100),
            backed=int(ideas.BACKED * 100), quotes_off=off,
            quotes=prices.status(session),
            downloaded=0 if off else len(
                catalog.keys() & prices.recent(session, date.today()).keys()
            ),
        )

    def own_search(session: Session, user: User, search_id: int) -> IdeaSearch:
        found = session.get(IdeaSearch, search_id)
        if found is None or found.user_id != user.id:
            raise HTTPException(404)
        return found

    def screened(
        request: Request, session: Session, user: User
    ) -> tuple[screener.Criteria, list[str], screener.Result, list[screener.Row], str, bool]:
        """Los filtros de la dirección aplicados al catálogo, y las filas ya ordenadas."""
        params = request.query_params
        criteria, wrong = screener.read(params.multi_items())
        everything = screener.build(session, user, date.today())
        result = screener.apply(everything, criteria)
        sort = params.get("orden", "")
        sort = sort if sort in screener.SORTS else screener.DEFAULT_SORT
        way = params.get("sentido", "")
        down = way == "desc" if way in ("asc", "desc") else screener.SORTS[sort][1]
        rows = result.unknown if params.get("faltan") else result.rows
        return criteria, wrong, result, screener.order(rows, sort, down), sort, down

    @app.get("/screener")
    def screen(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        criteria, wrong, result, rows, sort, down = screened(request, session, user)
        params = request.query_params
        view = params.get("vista", "")
        view = view if view in screener.VIEWS else "resumen"
        state = {"vista": view, "orden": sort, "sentido": "desc" if down else "asc"}
        if params.get("faltan"):
            state["faltan"] = "1"

        def link(**change: str) -> str:
            """La misma búsqueda cambiando la vista, el orden o las que faltan."""
            new = {k: v for k, v in {**state, **change}.items() if v}
            return "/screener?" + urlencode([*criteria.query(), *new.items()])

        return page(
            request, "screener.html", user=user, c=criteria, wrong=wrong, result=result, rows=rows,
            sort=sort, down=down, sorts=screener.SORTS, view=view, state=state, link=link,
            saved=screener.saved(session, user, result.everything),
            views=screener.VIEWS, ranges=screener.RANGES, ready=screener.READY,
            coverage=screener.coverage(result.everything), markets=watch.MARKETS,
            search_metals=screener.METALS, countries=screener.countries(),
            all_stages=companies.STAGES, ownership=screener.OWNERSHIP, trends=screener.TRENDS,
            closes=closes.progress(session) if closes.allowed(session, user) else None,
            news_kinds=screener.NEWS, quotes_off=prices.off(user), old_cash=ideas.OLD_CASH,
        )

    def own_screen(session: Session, user: User, screen_id: int) -> Screen:
        found = session.get(Screen, screen_id)
        if found is None or found.user_id != user.id:
            raise HTTPException(404)
        return found

    def seen_now(session: Session, user: User, query: str) -> list[str]:
        criteria, _ = screener.read(parse_qsl(query))
        return [r.key for r in screener.matches(session, user, criteria, date.today())]

    @app.post("/screener/guardar")
    def save_screen(
        request: Request, nombre: str = Form("", max_length=80),
        busqueda: str = Form("", max_length=2000), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Guarda los filtros. Con un nombre que ya existe, los sustituye."""
        name = nombre.replace("\x00", "").strip()
        given = dict(pairs := parse_qsl(busqueda))
        criteria, _ = screener.read(pairs)
        # Se guarda lo que se ha entendido, no lo que llega.
        look: dict[str, Collection[str]] = {
            "vista": screener.VIEWS, "orden": screener.SORTS, "sentido": ("asc", "desc"),
        }
        query = urlencode(
            [*criteria.query(), *((k, given[k]) for k, ok in look.items() if given.get(k) in ok)]
        )
        to = f"/screener?{query}"
        if not name:
            return back(request, to, "Ponle un nombre a la búsqueda.", False)
        if not criteria.query():
            return back(request, to, "Pon algún filtro antes de guardar.", False)
        own = list(session.scalars(select(Screen).where(Screen.user_id == user.id)))
        screen = next((s for s in own if s.name == name), None)
        if screen is None:
            if len(own) >= screener.MAX_SAVED:
                return back(
                    request, to, f"Ya tienes {screener.MAX_SAVED} búsquedas: borra alguna.", False
                )
            screen = Screen(user_id=user.id, name=name)
        screen.query, screen.seen = query, seen_now(session, user, query)
        screen.seen_at = datetime.now(UTC)
        session.add(screen)
        session.commit()
        return back(request, to, f"Búsqueda guardada: {name}.")

    @app.post("/screener/{screen_id}/vista")
    def screen_seen(
        request: Request, screen_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        screen = own_screen(session, user, screen_id)
        screen.seen, screen.seen_at = seen_now(session, user, screen.query), datetime.now(UTC)
        session.commit()
        return RedirectResponse(f"/screener?{screen.query}", 303)

    @app.post("/screener/{screen_id}/borrar")
    def delete_screen(
        request: Request, screen_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        screen = own_screen(session, user, screen_id)
        session.delete(screen)
        session.commit()
        return back(request, "/screener", f"Búsqueda borrada: {screen.name}.")

    @app.get("/comparar")
    def compare(
        request: Request, c: list[str] = Query([], max_length=50),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """Unas pocas compañías del catálogo en columnas, en el orden en que se eligen."""
        catalog = companies.catalog()
        keys_asked = [k for k in dict.fromkeys(c) if k in catalog][:screener.MAX_COMPARED]
        rows = screener.build(session, user, date.today(), keys_asked) if keys_asked else []
        return page(
            request, "comparar.html", user=user, rows=rows, most=screener.MAX_COMPARED,
            without={r.key: "/comparar?" + urlencode(
                [("c", x.key) for x in rows if x.key != r.key]
            ) for r in rows},
            others=sorted(
                ((k, x.name) for k, x in catalog.items() if x.projects and k not in keys_asked),
                key=lambda x: x[1].lower(),
            ),
        )

    @app.get("/screener.xlsx")
    def screen_file(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        rows = screened(request, session, user)[3]
        return Response(
            screener.workbook(rows),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=screener.xlsx"},
        )

    @app.get("/ideas")
    def latest_ideas(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        return ideas_page(request, user, session, session.scalar(
            select(IdeaSearch).where(IdeaSearch.user_id == user.id)
            .order_by(IdeaSearch.id.desc()).limit(1)
        ))

    @app.post("/ideas")
    def search_ideas(
        request: Request, metal: str = Form(""), mercado: str = Form(""),
        incluir: str = Form("", max_length=1), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        if (metal and metal not in companies.METALS) or (mercado and mercado not in watch.MARKETS):
            raise HTTPException(400)
        skip = {} if incluir else own_names(session, user, followed_by(session, user))
        found = ideas.search(session, user, date.today(), metal, mercado, skip)
        return RedirectResponse(f"/ideas/{found.id}", 303)

    @app.post("/ideas/cotizaciones")
    def update_prices(request: Request, user: User = Depends(current_user)):
        if not prices.allowed(user):
            return back(request, "/ideas", "La conexión con Finnhub está apagada.", False)
        if prices.start() is None:
            return back(request, "/ideas", "Ya hay una descarga en marcha.")
        return RedirectResponse("/ideas", 303)

    @app.get("/ideas/{search_id}")
    def saved_ideas(
        request: Request, search_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        return ideas_page(request, user, session, own_search(session, user, search_id))

    @app.post("/ideas/{search_id}/borrar")
    def delete_ideas(
        request: Request, search_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        session.delete(own_search(session, user, search_id))
        session.commit()
        return back(request, "/ideas", "Búsqueda borrada.")

    @app.post("/actualizar")
    def update_now(request: Request, user: User = Depends(current_user)):
        if not refresh.configured_for(user):
            return back(request, "/", "La descarga automática no está configurada.", False)
        if refresh.start(user.id) is None:
            return back(request, "/", "Ya hay una actualización en marcha.")
        return RedirectResponse("/", 303)

    @app.post("/historico")
    def fetch_history(request: Request, user: User = Depends(current_user)):
        if not refresh.configured_for(user):
            return back(request, "/cuadre", "La descarga automática no está configurada.", False)
        if refresh.start(user.id, history=True) is None:
            return back(request, "/cuadre", "Ya hay una actualización en marcha.")
        return RedirectResponse("/cuadre", 303)

    @app.get("/cotizaciones")
    def quotes_now(
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ) -> dict[str, dict[str, str]]:
        """Para las pantallas abiertas. Si toca, lanza otra vuelta a la lista completa."""
        if prices.allowed(user):
            prices.keep_fresh(session)
        return live_quotes(session, user)

    @app.get("/mercado/directo")
    def market_live(
        desde: int | None = Query(None, ge=0, le=9_999_999_999_999),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ) -> dict:
        """Los precios de la pantalla abierta. Con `desde`, solo lo llegado después."""
        metals.keep_fresh(session)
        quotes = prices.allowed(user)
        if quotes:
            prices.keep_fresh(session)
            stream.keep_open()
        since = datetime.fromtimestamp(desde / 1000, UTC) if desde is not None else None
        return live.feed(session, datetime.now(UTC), quotes, since)

    @app.get("/mercado/recorrido")
    def market_path(
        valor: str = Query(max_length=80), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ) -> list[list[float]]:
        if not valor.startswith(metals.PREFIX) and not prices.allowed(user):
            raise HTTPException(404)
        return live.path(session, valor, datetime.now(UTC))

    def own_quotes(
        session: Session, user: User, held: list[panel.Position]
    ) -> tuple[list[dict], int]:
        """Lo que tiene o sigue y cotiza en EE. UU., y cuántas se quedan sin precio."""
        edits = companies.edits(session, user)
        found: dict[str, tuple[str, str]] = {}
        for x in held:
            if x.instrument.asset_class == "STK":
                key = companies.profile(x.instrument, edits).key
                found[key] = (x.name, f"/compania/{x.instrument.id}")
        for f in watch.build(session, user, {x.instrument.id for x in held}):
            found.setdefault(f.profile.key, (f.name, f.link))
        now = live_quotes(session, user)
        rows = [
            {"key": key, "name": name, "link": link}
            for key, (name, link) in found.items() if key in now
        ]
        return sorted(rows, key=lambda r: r["name"].lower()), len(found) - len(rows)

    @app.get("/sesion")
    def floor(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """La sesión, valor a valor. Los precios los pide la pantalla a `/mercado/directo`."""
        now, off = datetime.now(UTC), prices.off(user)
        found = mine.build(session, user, date.today())
        return page(
            request, "sesion.html", user=user, quotes_off=off, found=found,
            feed=live.feed(session, now, not off), own=mine.payload(found, hides(request)),
        )

    @app.get("/mercado")
    def pulse(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        today = date.today()
        items = market.indicators(session, today)
        held = panel.positions(portfolio.build(session, user, today))
        off = prices.off(user)
        followed, unquoted = ([], 0) if off else own_quotes(session, user, held)
        return page(
            request, "mercado.html", quotes_off=off, mine=followed, unquoted=unquoted,
            feed=live.feed(session, datetime.now(UTC), not off),
            m=metals.board(session, datetime.now(UTC)),
            clock=venues.clock(datetime.now(UTC), TIMEZONE), board=bourses.board(session, today),
            user=user, items=items, groups=market.groups(items),
            missing=market.missing(items),
            own=market.own(panel.Book(session, user), held), charts=market.payload(items),
        )

    @app.get("/operaciones")
    def entries(
        request: Request, valor: str = Query("", max_length=40), desde: str = "", hasta: str = "",
        revisar: str = "", pagina: int = Query(1, ge=1, le=100_000),
        tipo: list[str] = Query([], max_length=50),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        error = None
        since = until = None
        try:
            since = manual.day(desde) if desde else None
            until = manual.day(hasta) if hasta else None
        except manual.ManualError as exc:
            error = str(exc)
        chosen = tuple(k for k in ENTRY_KINDS if k in tipo)
        wanted = portfolio.EntryFilter(valor.strip(), since, until, bool(revisar), pagina, chosen)
        query = {
            "valor": wanted.symbol, "tipo": wanted.kinds, "desde": since or "",
            "hasta": until or "", "revisar": "1" if wanted.review else "",
        }
        return page(
            request, "operaciones.html", user=user, today=date.today(), error=error, f=wanted,
            found=portfolio.list_entries(session, user, wanted),
            query=urlencode({k: v for k, v in query.items() if v}, doseq=True),
            accounts=user_accounts(session, user, "manual"),
        )

    @app.post("/operaciones")
    async def add_entry(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        form = {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
        account_id = form.get("cuenta", "")
        account = own_account(session, user, int(account_id) if account_id.isdecimal() else 0)
        if account.kind != "manual":
            raise HTTPException(400, "Esta cuenta se alimenta solo con informes")
        try:
            manual.save(session, account, manual.read(form))
        except manual.ManualError as exc:
            return back(request, "/operaciones", str(exc), False)
        session.commit()
        return back(request, "/operaciones", "Operación guardada.")

    def same_entries(request: Request) -> str:
        """La lista de operaciones, con el filtro y la página que se estaban viendo."""
        here = came_from(request)
        return here if urlsplit(here).path == "/operaciones" else "/operaciones"

    @app.post("/operaciones/marcadas")
    def mark_entries(
        request: Request, accion: Literal["revisar", "anular"] = Form(),
        marcada: list[int] = Form([], max_length=2000), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Da por revisadas o anula las operaciones marcadas en la tabla."""
        to, ids = same_entries(request), set(marcada)
        if not ids:
            return back(request, to, "Selecciona antes alguna operación.", False)
        found = session.scalars(
            select(Entry).join(Entry.account).where(Account.user_id == user.id, Entry.id.in_(ids))
        ).all()
        if len(found) != len(ids):
            raise HTTPException(404)
        live_ones = [e for e in found if e.voided_at is None]
        if accion == "anular":
            for e in live_ones:
                e.voided_at = datetime.now(UTC)
            session.commit()
            return back(request, to, f"Operaciones anuladas: {len(live_ones)}.")
        pending = [e for e in live_ones if e.review]
        if not pending:
            return back(request, to, "Ninguna de las seleccionadas estaba por revisar.", False)
        for e in pending:
            e.review = None
        session.commit()
        return back(request, to, f"Operaciones marcadas como revisadas: {len(pending)}.")

    @app.post("/operaciones/{entry_id}/anular")
    def void_entry(
        request: Request, entry_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        entry = own_entry(session, user, entry_id)
        entry.voided_at = entry.voided_at or datetime.now(UTC)
        session.commit()
        return back(
            request, same_entries(request), "Operación anulada. Sigue visible en el historial.")

    @app.post("/operaciones/{entry_id}/revisada")
    def reviewed(
        request: Request, entry_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        own_entry(session, user, entry_id).review = None
        session.commit()
        return back(request, same_entries(request), "Marcada como revisada.")

    @app.get("/importar")
    def import_form(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        return page(
            request, "importar.html", user=user, today=date.today(),
            accounts=user_accounts(session, user, "manual"),
        )

    @app.post("/cuentas")
    def add_account(
        request: Request, nombre: str = Form(max_length=80), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        name = nombre.strip()
        if not name:
            return back(request, "/importar", "Escribe un nombre para la cuenta.", False)
        if any(a.name.lower() == name.lower() for a in user_accounts(session, user)):
            return back(request, "/importar", "Ya tienes una cuenta con ese nombre.", False)
        session.add(Account(user_id=user.id, name=name, kind="manual"))
        session.commit()
        return back(request, "/importar", f"Cuenta «{name}» creada.")

    @app.post("/importar/flex")
    def import_flex(
        request: Request, archivo: UploadFile, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        content = archivo.file.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            return back(request, "/importar", "El archivo supera los 20 MB.", False)
        try:
            result = importing.import_statements(session, user.id, flex.parse(content), "archivo")
        except flex.FlexError as exc:
            return back(request, "/importar", str(exc), False)
        session.commit()
        return back(
            request, "/cuadre",
            f"{result['new']} apuntes nuevos, {result['known']} ya guardados, "
            f"{result['positions']} posiciones y {result['review'] + result['changed']} "
            "por revisar.",
        )

    @app.post("/importar/degiro")
    def import_degiro(
        request: Request, archivos: list[UploadFile], fecha: str = Form(""),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        to = "/importar#degiro"
        if len(archivos) > MAX_FILES:
            return back(request, to, "Sube como mucho 10 archivos cada vez.", False)
        files = []
        for x in archivos:
            content = x.file.read(MAX_UPLOAD + 1)
            if len(content) > MAX_UPLOAD:
                return back(request, to, "El archivo supera los 20 MB.", False)
            files.append((x.filename or "", content))
        try:
            on = manual.day(fecha) if fecha else date.today()
            result = degiro.import_files(session, user, files, on)
        except (degiro.DegiroError, manual.ManualError) as exc:
            session.rollback()
            return back(request, to, str(exc), False)
        session.commit()
        return back(request, "/operaciones", degiro.summary(result), result.clean)

    @app.post("/importar/csv")
    def import_csv(
        request: Request, archivo: UploadFile, cuenta: int = Form(),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        account = own_account(session, user, cuenta)
        if account.kind != "manual":
            raise HTTPException(400, "Esta cuenta se alimenta solo con informes")
        content = archivo.file.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            return back(request, "/importar", "El archivo supera los 20 MB.", False)
        try:
            result = manual.import_csv(session, account, content)
        except manual.ManualError as exc:
            session.rollback()
            return back(request, "/importar", str(exc), False)
        session.commit()
        return back(
            request, "/operaciones",
            f"{result['new']} operaciones nuevas y {result['known']} ya guardadas.",
        )

    @app.get("/plantilla.csv")
    def csv_template(user: User = Depends(current_user)):
        return PlainTextResponse(
            "\ufeff" + ";".join(manual.COLUMNS) + "\n", media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=plantilla-operaciones.csv"},
        )

    @app.get("/cuadre")
    def reconcile(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        return page(
            request, "cuadre.html", user=user, checks=portfolio.reconcile(session, user),
            periods=[
                (account, portfolio.coverage(session, account))
                for account in user_accounts(session, user, "ibkr")
            ],
            r=refresh.status(session, user),
        )

    @app.post("/cuadre/{account_id}/{instrument_id}")
    async def add_missing_buy(
        request: Request, account_id: int, instrument_id: int,
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        account = own_account(session, user, account_id)
        instrument = own_instrument(session, user, instrument_id)
        if account.kind != "ibkr":
            raise HTTPException(400, "Las cuentas manuales se completan en Operaciones")
        form = {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
        try:
            manual.save_missing_buy(session, account, instrument, form)
        except manual.ManualError as exc:
            return back(request, "/cuadre", str(exc), False)
        session.commit()
        return back(
            request, "/cuadre",
            f"{instrument.symbol}: compra guardada. Si te equivocas, anúlala en Operaciones.",
        )

    @app.get("/fiscalidad")
    def taxes(
        request: Request, ejercicio: int | None = None, vender: list[int] = Query([]),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        today = datetime.now(TIMEZONE).date()
        report = tax.build(session, user, today, ejercicio, set(vender)) if tax.zone(user) else None
        return page(
            request, "fiscalidad.html", user=user, t=report, today=today,
            available=tax.available(user), **residence_data(),
            who={g.symbol: g.instruments[-1] for g in report.groups} if report else {},
        )

    def adviser_report(session: Session, user: User, year: int) -> tax_report.AdviserReport:
        if tax.zone(user) is None:
            raise HTTPException(404)
        now = datetime.now(TIMEZONE)
        report = tax.build(session, user, now.date(), year)
        if report.year != year:
            raise HTTPException(404)
        return tax_report.build(report, now)

    @app.get("/fiscalidad/informe")
    def tax_report_page(
        request: Request, ejercicio: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        i18n.use(i18n.SOURCE)  # lo lee un gestor español
        return page(request, "informe.html", r=adviser_report(session, user, ejercicio))

    @app.get("/fiscalidad/informe.xlsx")
    def tax_report_sheet(
        ejercicio: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        content = tax_report.workbook(adviser_report(session, user, ejercicio))
        return Response(
            content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename=informe-fiscal-{ejercicio}.xlsx"
            },
        )

    def back_to(request: Request, instrument: Instrument, done: str) -> Response:
        """A «Valores», con ese valor abierto."""
        where = f"/valores?valor={instrument.id}#valor-{instrument.id}"
        return back(request, where, done)

    @app.get("/valores")
    def instruments(
        request: Request, valor: int = 0, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        edits = companies.edits(session, user)
        now = {r.instrument.id for r in portfolio.build(session, user, date.today()).rows}
        held: list[companies.Sheet] = []
        past: list[companies.Sheet] = []
        for i in user_instruments(session, user):
            profile = companies.profile(i, edits)
            listed = None if i.name or profile.company else symbols.get(
                session, companies.market(i) or "", i.symbol)
            sheet = companies.sheet(i, profile, listed.name if listed else "")
            (held if i.id in now else past).append(sheet)
        return page(
            request, "valores.html", user=user, today=date.today(), held=held, past=past,
            # Lo que ya no está en cartera no cuenta en ningún gráfico: no se pregunta.
            pending=[s for s in held if s.missing], opened=valor, metals_list=METALS,
            stages=STAGES, countries=companies.countries(),
            catalog=sorted(companies.catalog().values(), key=lambda c: c.name.lower()),
            no_company=companies.NO_COMPANY,
        )

    @app.post("/valores/{instrument_id}")
    def classify(
        request: Request, instrument_id: int, metal: str = Form(""), stage: str = Form(""),
        country: str = Form("", max_length=60), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        instrument = own_instrument(session, user, instrument_id)
        if (metal and metal not in METALS) or (stage and stage not in STAGES):
            raise HTTPException(400)
        instrument.metal, instrument.stage = metal or None, stage or None
        instrument.country = country.strip() or None
        session.commit()
        return back_to(request, instrument, f"{instrument.symbol}: clasificación guardada.")

    @app.post("/valores/{instrument_id}/compania")
    def choose_company(
        request: Request, instrument_id: int, compania: str = Form(""),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        instrument = own_instrument(session, user, instrument_id)
        if compania not in ("", companies.NO_COMPANY) and compania not in companies.catalog():
            raise HTTPException(400)
        instrument.company_key = compania or None
        session.commit()
        return back_to(request, instrument, f"{instrument.symbol}: compañía guardada.")

    def own_project(
        session: Session, user: User, instrument_id: int, key: str
    ) -> tuple[Instrument, companies.Profile, companies.Project | None]:
        instrument = own_instrument(session, user, instrument_id)
        profile = companies.profile(instrument, companies.edits(session, user))
        project = next((p for p in profile.projects if p.key == key), None)
        if key and project is None:
            raise HTTPException(404)
        return instrument, profile, project

    @app.get("/valores/{instrument_id}/proyecto")
    def project_form(
        request: Request, instrument_id: int, clave: str = "",
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        instrument, profile, project = own_project(session, user, instrument_id, clave)
        return page(
            request, "proyecto.html", user=user, i=instrument, profile=profile, p=project,
            original=profile.original(clave), project_metals=PRODUCTS,
            project_stages=companies.STAGES,
        )

    @app.post("/valores/{instrument_id}/proyecto")
    def save_project(
        request: Request, instrument_id: int, clave: str = Form(""),
        nombre: str = Form(max_length=120), metales: list[str] = Form([]),
        pais: str = Form(max_length=60), fase: str = Form(), participacion: str = Form(""),
        fuente: str = Form("", max_length=500), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        instrument, profile, project = own_project(session, user, instrument_id, clave)
        form = f"/valores/{instrument.id}/proyecto" + (f"?clave={quote(clave)}" if clave else "")
        if fase not in companies.STAGES or any(m not in PRODUCTS for m in metales):
            raise HTTPException(400)
        if not (nombre.strip() and pais.strip() and metales):
            return back(request, form, "Faltan el nombre, el país o el metal.", False)
        try:
            stake = manual.number(participacion, "Participación") if participacion.strip() else None
        except manual.ManualError as exc:
            return back(request, form, str(exc), False)
        if stake is not None and not 0 < stake <= 100:
            return back(request, form, "La participación va de 0 a 100 %.", False)
        # El metal principal que ya había sigue siendo el primero.
        before = project.metals if project else ()
        companies.save_edit(
            session, user, profile.key,
            companies.Project(
                clave or f"propio:{uuid4()}", nombre.strip(),
                tuple(sorted(set(metales), key=lambda m: (
                    before.index(m) if m in before else len(before), PRODUCTS.index(m)
                ))),
                pais.strip(), fase, stake, fuente.strip(), date.today(),
            ),
        )
        session.commit()
        return back_to(request, instrument, f"{instrument.symbol}: proyecto guardado.")

    @app.post("/valores/{instrument_id}/proyecto/ocultar")
    def hide_project(
        request: Request, instrument_id: int, clave: str = Form(),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        instrument, profile, project = own_project(session, user, instrument_id, clave)
        if project is None:
            raise HTTPException(404)
        companies.save_edit(
            session, user, profile.key, replace(project, hidden=True, checked=date.today())
        )
        session.commit()
        return back_to(request, instrument, f"{instrument.symbol}: proyecto quitado.")

    @app.post("/valores/{instrument_id}/proyecto/restaurar")
    def restore_project(
        request: Request, instrument_id: int, clave: str = Form(),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        instrument, profile, _ = own_project(session, user, instrument_id, clave)
        if profile.original(clave) is None:
            raise HTTPException(400, "Este proyecto lo añadiste tú: no hay otra versión")
        edit = companies.find_edit(session, user, profile.key, clave)
        if edit is not None:
            session.delete(edit)
        session.commit()
        return back_to(request, instrument, f"{instrument.symbol}: proyecto como estaba.")

    def held_ids(session: Session, user: User) -> set[int]:
        return {r.instrument.id for r in portfolio.build(session, user, date.today()).rows}

    def own_targets(session: Session, user: User, key: str) -> list[locate.Target]:
        found = locate.targets(session, user, held_ids(session, user), key)
        if key and not found:
            raise HTTPException(404)
        return found

    def places_page(key: str) -> str:
        return "/ubicaciones" + (f"?{urlencode({'compania': key})}" if key else "")

    @app.get("/ubicaciones")
    def project_places(
        request: Request, compania: str = Query("", max_length=80),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """Los proyectos sin situar de sus compañías o, con una elegida, todos los suyos."""
        found = own_targets(session, user, compania)
        settings, problem = connection(user)
        searching = settings if settings and ai.searcher(settings) else None
        today = date.today()
        return page(
            request, "ubicaciones.html", user=user, key=compania, problem=problem, maps=links.maps,
            groups=[
                (t, [(p, places.at(t.profile, p), places.own_place(p),
                      places.details(t.profile, p)) for p in shown])
                for t in found if (shown := [
                    p for p in t.profile.visible
                    if compania or p in t.missing or places.own_place(p)
                    or places.details(t.profile, p)])
            ],
            missing=sum(len(t.missing) for t in found),
            pending=(pending := [(t, x) for t in found if (
                x := t.wants(None if compania else today))]),
            again=(again := [] if pending else [(t, x) for t in found if (x := t.wants())]),
            searching=searching, last=locate.last(session, user),
            running=refresh.running(session, locate.LOCK),
            cost=locate.expected(
                searching, locate.requests(pending or again)) if searching else None,
        )

    @app.post("/ubicaciones")
    def save_place(
        request: Request, compania: str = Form(max_length=80),
        proyecto: str = Form(max_length=80), coordenadas: str = Form("", max_length=200),
        volver: str = Form("", max_length=80), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Guarda la ubicación escrita. En blanco, vuelve a la que hubiera."""
        [target] = own_targets(session, user, compania)
        project = next((p for p in target.profile.visible if p.key == proyecto), None)
        if project is None:
            raise HTTPException(404)
        to = places_page(compania if volver else "")
        if not coordenadas.strip():
            locate.forget(session, user, target.key, project.key)
            session.commit()
            return back(request, to, f"{project.name}: ubicación quitada.")
        try:
            point = coordinates.read(coordenadas, project.country)
        except coordinates.PlaceError as exc:
            return back(request, to, str(exc), False)
        locate.save(session, user.id, target.key, project, point, companies.HAND)
        session.commit()
        return back(request, to, f"{project.name}: ubicación guardada.")

    @app.post("/ubicaciones/dato")
    def drop_finding(
        request: Request, compania: str = Form(max_length=80),
        proyecto: str = Form(max_length=80), dato: str = Form(max_length=8),
        volver: str = Form("", max_length=80), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Quita un dato que copió la IA. No lo vuelve a buscar hasta dentro de tres meses."""
        [target] = own_targets(session, user, compania)
        if dato not in findings.GROUPS:
            raise HTTPException(404)
        findings.forget(session, user, target.key, proyecto, dato)
        session.commit()
        return back(request, places_page(compania if volver else ""), "Dato quitado.")

    @app.post("/ubicaciones/buscar")
    def search_places(
        request: Request, compania: str = Form("", max_length=80),
        otra: str = Form("", max_length=1),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """Lo que falta. Con `otra`, también lo que se buscó hace poco y no apareció."""
        found = own_targets(session, user, compania)
        settings, _ = connection(user)
        to, today = places_page(compania), date.today()
        if settings is None or ai.searcher(settings) is None:
            return back(request, to, "Para buscar hace falta conectar Claude en Ajustes.", False)
        chosen = [(t, x) for t in found if (x := t.wants(None if compania or otra else today))]
        if not chosen:
            return back(request, to, "No queda nada por buscar.")
        if locate.start(user, chosen, settings) is None:
            return back(request, to, "Ya hay una búsqueda en marcha.", False)
        return RedirectResponse(to, 303)

    @app.post("/valores/{instrument_id}/precio")
    def add_price(
        request: Request, instrument_id: int, fecha: str = Form(), precio: str = Form(),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        instrument = own_instrument(session, user, instrument_id)
        try:
            manual.set_price(
                session, instrument, manual.day(fecha), manual.number(precio, "Precio")
            )
        except manual.ManualError as exc:
            return back(request, "/valores", str(exc), False)
        session.commit()
        return back_to(request, instrument, f"{instrument.symbol}: precio guardado.")

    def connection(
        user: User, a: Analysis | None = None
    ) -> tuple[ai.Settings | None, str | None]:
        """La conexión con la IA y, si está mal configurada, el motivo.

        Un análisis pedido a otra IA sigue con ella: a medias no se cambia de modelo sin decirlo.
        """
        if a is not None and "ia" in a.steps:
            if other := ai.others(user).get(a.steps["ia"]):
                return other, None
            if a.status != agents.DONE:
                return None, (
                    "La IA elegida para este análisis ya no está conectada. Revísala en Ajustes."
                )
        try:
            settings = ai.settings_for(user)
        except ai.AIError as exc:
            return None, str(exc)
        session = object_session(user)
        # Solo se le dice a quien administra las claves: a los demás no les consta que existan.
        if settings is None and session and connections.manages(session, user) and (
            connections.other_email(user, "ia")
        ):
            return None, (
                "La IA está configurada, pero con un correo distinto del que usas para entrar. "
                "Se corrige en Ajustes."
            )
        return settings, None

    def connected_ais(user: User) -> dict[str, ai.Settings]:
        """La principal, sin número, y las demás."""
        first = connection(user)[0]
        return {**({"": first} if first else {}), **ai.others(user)}

    def chat_ais(user: User) -> tuple[dict[str, ai.Settings], str | None]:
        """Con qué IA puede hablar el asistente y, si con ninguna, el motivo si se conoce."""
        first, problem = connection(user)
        return assistant.choices(first, ai.others(user)), problem

    def quote_of(session: Session, found: studies.Subject | None) -> quotes.Quote:
        """Se pregunta solo por la compañía elegida, y si no tiene ya un precio guardado."""
        symbol = studies.listing(session, found) if found and not found.price else None
        return quotes.last(symbol, date.today()) if symbol else quotes.Quote()

    @app.get("/analisis")
    def analyses(
        request: Request, buscar: str = Query("", max_length=80),
        compania: str = Query("", max_length=120), clave: str = Query("", max_length=80),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """El buscador o, con una compañía elegida, su petición. Elegirla no envía nada."""
        settings, problem = connection(user)
        if clave or compania:
            found = studies.subject(session, user, clave) if clave else None
            if clave and found is None:
                return back(request, "/analisis", "No encuentro esa compañía.", False)
            past = studies.history(
                session, user, found.keys if found else [], found.name if found else compania
            )
            search = settings is not None and ai.searcher(settings) is not None
            quote = quote_of(session, found) if settings else quotes.Quote()
            return page(
                request, "analisis_nuevo.html", user=user, s=settings, found=found,
                company=found.name if found else compania, past=past, search=search,
                sites=(found.sites if found else []) or studies.last_sites(past),
                notes=studies.notes(session, found.key) if found else [],
                cost=studies.costs(settings, [], False, search) if settings else None,
                quote=quote, quotes_on=quotes.configured(),
                currencies=(found.currencies if found else []) or SHARE_CURRENCIES,
                slots=studies.PASTED,
            )
        items, text = studies.choices(session, user), buscar.strip()
        listed, pending = symbols.progress(session)
        mine = {k for x in items for k in x.get("x", [])}
        every = [
            *items, *(x for x in symbols.outside(session) if x["k"] not in mine)
        ] if text else []
        results = studies.find(every, text)[:30]
        return page(
            request, "analisis.html", user=user, s=settings, problem=problem, items=items,
            text=text, results=results, generic=sorted(companies.GENERIC),
            similar=studies.close(every, text)[:5] if text and not results else [],
            listed=listed, pending=pending,
            groups=studies.groups(session.scalars(
                select(Analysis).where(Analysis.user_id == user.id).order_by(Analysis.id.desc())
            )),
            roles=agents.ROLES,
        )

    @app.get("/analisis/simbolos")
    def listed_symbols(
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """La lista pública entera, para buscar en el navegador sin que salga lo escrito."""
        found = [[x["n"], x["t"][0], x["b"], x["k"]] for x in symbols.outside(session)]
        return JSONResponse(found, headers={"Cache-Control": "private, max-age=3600"})

    async def documents(
        request: Request, session: Session, key: str | None, search: bool
    ) -> tuple[dict[str, str], Decimal, list[AnalysisSource]]:
        """Lo escrito en el formulario, el precio y los documentos. Lanza ManualError."""
        data = await request.form()
        form = {k: v for k, v in data.items() if isinstance(v, str)}
        price = manual.number(form.get("precio", ""), "Precio de la acción")
        if price <= 0:
            raise manual.ManualError("Falta el precio de la acción.")
        chosen = [v for v in data.getlist("nota") if isinstance(v, str)]
        sources = studies.read_documents(
            session, form, chosen, form.get("clave", "") if key is None else key,
            needed=not (search and form.get("buscar")),
        )
        if studies.length(sources) > agents.MAX_CHARACTERS:
            raise manual.ManualError(
                f"Los documentos suman {spanish(Decimal(studies.length(sources)), 0)} caracteres "
                f"y el máximo es {spanish(Decimal(agents.MAX_CHARACTERS), 0)}. Quédate con los "
                "apartados importantes."
            )
        return form, price, sources

    def dollar(session: Session, currency: str) -> Decimal:
        rate = fx.rate(session, "USD", currency, date.today())
        if rate is None:
            raise manual.ManualError(
                f"Falta un cambio reciente entre USD y {currency}: actualiza las divisas."
            )
        return rate

    @app.post("/analisis")
    async def new_analysis(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Guarda la petición. Solo se envía con `enviar`, que está junto a las advertencias."""
        settings = connection(user)[0]
        if settings is None:
            return back(request, "/analisis", "La conexión con la IA está apagada.", False)
        search = ai.searcher(settings) is not None
        here = "/analisis"
        try:
            data = await request.form()
            key, name = str(data.get("clave", "")), str(data.get("compania", "")).strip()[:120]
            found = studies.subject(session, user, key) if key else None
            if (key and found is None) or not (found or name):
                raise manual.ManualError("Falta el nombre de la compañía.")
            here += "?" + urlencode({"clave": found.key} if found else {"compania": name})
            form, price, sources = await documents(
                request, session, found.key if found else "", search
            )
            currency = form.get("divisa", "")
            if currency not in SHARE_CURRENCIES:
                raise manual.ManualError("Elige una divisa de la lista.")
            sites: list[str] = []
            if search and form.get("buscar"):
                sites = found.sites if found else []
                if not sites:
                    sites = [companies.site(form.get("web", ""))]
                if not sites[0]:
                    raise manual.ManualError(
                        "Escribe la web oficial de la compañía. SEDAR+ y las bolsas no valen: "
                        "no admiten lecturas automáticas."
                    )
            quote = await run_in_threadpool(quote_of, session, found)
            past = quote.history if quote.currency == currency else None
            analysis = Analysis(
                user_id=user.id, company=found.name[:120] if found else name,
                company_key=found.key if found else "", updates=0, share_price=price,
                currency=currency, fx=dollar(session, currency), status=agents.DRAFT,
                language=user.writing,
                provider="", model="", steps={
                    **(studies.order(sites) if sites else {}),
                    **({"historico": past} if past else {}),
                },
            )
        except manual.ManualError as exc:
            return back(request, here, str(exc), False)
        studies.save(session, analysis, sources)
        if form.get("enviar") and agents.start(session, analysis, settings) is None:
            return back(
                request, f"/analisis/{analysis.id}",
                "Ya hay un análisis en marcha. Espera a que termine para enviar este.", False,
            )
        return RedirectResponse(f"/analisis/{analysis.id}", 303)

    @app.post("/analisis/{analysis_id}/actualizar")
    async def update_analysis(
        request: Request, analysis_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Prepara una actualización. No envía nada: se confirma en la pantalla siguiente."""
        before = own_analysis(session, user, analysis_id)
        here = f"/analisis/{before.id}"
        settings = connection(user, before)[0]
        if settings is None:
            return back(request, here, "La conexión con la IA está apagada.", False)
        if before.status != agents.DONE:
            return back(request, here, "Solo se actualiza un análisis terminado.", False)
        sites = sites_of(session, user, before, settings)
        try:
            form, price, sources = await documents(
                request, session, before.company_key, bool(sites)
            )
            rate = dollar(session, before.currency)
        except manual.ManualError as exc:
            return back(request, here, str(exc), False)
        found = studies.subject(session, user, before.company_key) if before.company_key else None
        quote = await run_in_threadpool(quote_of, session, found)
        after = studies.update_of(
            session, before, price, rate, sources, sites if form.get("buscar") else (),
            quote.history if quote.currency == before.currency else None,
        )
        return RedirectResponse(f"/analisis/{after.id}", 303)

    def sites_of(
        session: Session, user: User, a: Analysis, settings: ai.Settings | None
    ) -> list[str]:
        """Webs donde se puede buscar para esta compañía. Ninguna si la búsqueda está apagada."""
        if settings is None or ai.searcher(settings) is None:
            return []
        found = studies.subject(session, user, a.company_key) if a.company_key else None
        return (found.sites if found else []) or studies.last_sites([a])

    @app.post("/analisis/{analysis_id}/entero")
    def redo_analysis(
        request: Request, analysis_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Prepara el análisis completo, con todos los documentos. Tampoco envía nada."""
        analysis = own_analysis(session, user, analysis_id)
        here = f"/analisis/{analysis.id}"
        if connection(user, analysis)[0] is None:
            return back(request, here, "La conexión con la IA está apagada.", False)
        if analysis.status == agents.RUNNING and agents.busy(session):
            return back(request, here, "Espera a que termine.", False)
        if analysis.status != agents.DONE and not analysis.updates:
            return RedirectResponse(here, 303)  # ya es completo
        if studies.length(agents.sources_of(session, analysis), True) > agents.MAX_CHARACTERS:
            return back(
                request, here, "Todos los documentos juntos pasan del máximo. Empieza un análisis "
                "nuevo con los apartados importantes.", False,
            )
        rate = fx.rate(session, "USD", analysis.currency, date.today())
        return RedirectResponse(f"/analisis/{studies.redo(session, analysis, rate).id}", 303)

    @app.post("/analisis/{analysis_id}/repetir")
    def repeat_analysis(
        request: Request, analysis_id: int, desde: str = Form(max_length=20),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """Repite los últimos agentes con lo ya leído. El coste está junto al botón."""
        analysis = own_analysis(session, user, analysis_id)
        here = f"/analisis/{analysis.id}"
        settings = connection(user, analysis)[0]
        if settings is None:
            return back(request, here, "La conexión con la IA está apagada.", False)
        if analysis.status != agents.DONE or desde not in studies.LAST or (
            desde == "compania" and agents.is_oil(analysis.steps)
        ):
            return RedirectResponse(here, 303)
        if agents.busy(session):
            return back(request, here, "Ya hay un análisis en marcha. Espera a que termine.", False)
        again = studies.repeat(session, analysis, desde)
        agents.start(session, again, settings)
        return RedirectResponse(f"/analisis/{again.id}", 303)

    def rival_options(user: User, a: Analysis, sources: list[AnalysisSource]) -> list[dict]:
        """Las otras IA a las que se puede pedir el mismo análisis, con lo que costaría."""
        # Los documentos ya están leídos, así que no se paga la búsqueda.
        return [
            {"slot": k, "name": ai.model_name(s.model), "mark": s.provider,
             "cost": studies.costs(s, sources, False, False)["full"]}
            for k, s in connected_ais(user).items() if s.model != a.model
        ]

    @app.post("/analisis/{analysis_id}/otra-ia")
    def ask_another(
        request: Request, analysis_id: int, ia: str = Form("", max_length=3),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """Prepara el mismo análisis para otra IA. No envía nada: se confirma en la siguiente."""
        analysis = own_analysis(session, user, analysis_id)
        here = f"/analisis/{analysis.id}"
        if (ia not in ai.others(user)) if ia else connection(user)[0] is None:
            return back(request, here, "Esa IA no está conectada.", False)
        if analysis.status != agents.DONE:
            return back(request, here, "El análisis no está terminado.", False)
        if studies.length(agents.sources_of(session, analysis), True) > agents.MAX_CHARACTERS:
            return back(
                request, here, "Todos los documentos juntos pasan del máximo. Empieza un análisis "
                "nuevo con los apartados importantes.", False,
            )
        return RedirectResponse(
            f"/analisis/{studies.second_opinion(session, analysis, ia).id}", 303)

    @app.get("/analisis/comparar")
    def compare_analyses(
        request: Request, a: list[int] = Query(max_length=20),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """Varios análisis de una compañía, lado a lado. No guarda ni envía nada."""
        wanted = [own_analysis(session, user, x) for x in dict.fromkeys(a)]
        first = wanted[0]
        past = [x for x in studies.siblings(session, user, first) if x.status == agents.DONE]
        # Solo de la misma compañía: con otras no tendría sentido.
        chosen = [x for x in wanted if x in past][:versus.MOST]
        if len(chosen) == 1:
            chosen = versus.pick(past, chosen[0])
        sources = {x.id: agents.sources_of(session, x) for x in chosen}
        return page(
            request, "analisis_comparar.html", user=user, company=first.company, first=first,
            v=versus.build(chosen, sources) if len(chosen) > 1 else None, past=past,
            chosen={x.id for x in chosen}, scenarios=agents.SCENARIOS,
            options=rival_options(user, first, sources.get(first.id, []))
            if first.status == agents.DONE else [],
        )

    def contrasts(session: Session, a: Analysis) -> contrast.Contrast | None:
        """Con los precios de mercado de hoy, que ya están guardados: no se pide nada fuera."""
        today = date.today()
        return agents.contrasts(
            a, market.spots(session, today), fx.rate(session, "EUR", "USD", today))

    def analysis_page(
        request: Request, user: User, session: Session, a: Analysis,
        sources: list[AnalysisSource], example: bool, typed_note: dict[str, str] | None = None,
    ) -> Response:
        chosen = request.query_params.get("escenario", "base")
        chosen = chosen if chosen in agents.SCENARIOS else "base"
        proposed = agents.scenario_inputs(a, chosen)
        oil = agents.is_oil(a.steps)
        labels = valuation.labels(oil)
        # Lo que se cambia en el formulario viaja en la dirección y no se guarda.
        typed = {k: v for k, v in request.query_params.items() if k in labels}
        calc, problem, fields = None, None, {k: str(v) for k, v in typed.items()}
        if "valoracion" in a.steps:
            try:
                x = valuation.read({**proposed, **typed})
                fields = {k: i18n.decimals(v) for k, v in valuation.write(x).items()}
                calc = {
                    "x": x, "r": valuation.value(x), "implied": valuation.implied_price(x),
                    "grid": valuation.grid(x),
                }
            except valuation.ValuationError as exc:
                problem = str(exc)
                if not typed:
                    fields = {
                        k: "; ".join(map(str, v)) if isinstance(v, list) else str(v)
                        for k, v in proposed.items()
                    }
        settings = None if example else connection(user, a)[0]
        running = a.status == agents.RUNNING and agents.busy(session)
        update, done = a.updates > 0, a.status == agents.DONE and not example
        search = settings is not None and ai.searcher(settings) is not None
        found = studies.subject(session, user, a.company_key) if done and a.company_key else None
        past = [] if example else studies.siblings(session, user, a)
        front = front_page(a, settings, example)
        shown = chapters.present(a)
        # Los ejemplos no son de nadie, y lo que no ha terminado aún no se puede comentar.
        own = remarks.Own(remarks.of(session, user, a)) if done else None
        return page(
            request, "analisis_ver.html", user=user, a=a, sources=sources, example=example,
            copies={} if example else papers.kinds(session, sources),
            roles=agents.team(oil, agents.is_venture(a.steps)), oil=oil,
            scenarios=agents.SCENARIOS, chosen=chosen, calc=calc,
            problem=problem, fields=fields, labels=labels, steps=valuation.STEPS,
            typed=bool(typed), running=running, s=settings,
            totals=agents.results(a) if "valoracion" in a.steps else {},
            repeats={
                k: agents.likely(settings, studies.length(sources), len(v))
                for k, v in studies.LAST.items() if k != "compania"
            } if settings and not example and studies.stale(a) else {},
            maximum=agents.estimate(settings, a.company, sources) if settings else None,
            length=studies.length(sources), update=update, base=a.steps.get("base"),
            advice=studies.advice(a, sources, date.today()) if update and not done else [],
            costs=studies.costs(
                settings, sources, update, search and "encargo" in a.steps
            ) if settings else None,
            stuck=search and gather.stuck(a, sources),
            again=gather.expected(settings, update) if settings else None,
            order=a.steps.get("encargo"), sites=sites_of(session, user, a, settings),
            rocks=report.rocks(a, i18n.language()), leads=report.leads(a, i18n.language()),
            money=report.money(a, i18n.language()),
            idea=report_company.idea(a, i18n.language()),
            sense=report_company.sense(a, i18n.language()),
            seen_company=report_company.company(a, i18n.language()),
            company_cost=agents.likely(
                settings, studies.length(sources), len(studies.LAST["compania"]) + 1,
            ) if settings and done and not oil and "estudios" not in a.steps.get(
                agents.COMPANY.key, {}) else None,
            top=studies.summary(a), contraste=contrasts(session, a),
            plain_texts=report.texts(a.language, oil), **front,
            chapters=chapters.build(a, a.steps.get("portada"), shown), own_notes=own,
            # Entera, porque la página también se enseña al corregir una nota, en otra dirección.
            path=f"/analisis/{'ejemplo' if example else a.id}", sure=chapters.confidence(a),
            view=view_of(
                "" if typed_note else request.query_params.get("parte", ""), typed_note,
                bool(typed) or "escenario" in request.query_params, shown, len(past), done, a,
            ),
            said=own.lines(a.currency) if own else [], typed_note=typed_note,
            stances=remarks.STANCES, longest=remarks.LONGEST,
            groups=valuation.OIL_GROUPS if oil else valuation.GROUPS,
            price=found.price if found else None,
            diff=studies.compare(a), slots=studies.PASTED,
            notes=studies.notes(session, a.company_key, sources) if done else [],
            past=past, rivals=[x for x in past if x.status == agents.DONE and x.id != a.id],
            options=rival_options(user, a, sources) if done else [],
            started=versus.started_by(a),
            **criteria_of(user, a, sources, settings),
        )

    def view_of(
        asked: str, typed_note: dict[str, str] | None, sums: bool, shown: list[str], past: int,
        done: bool, a: Analysis,
    ) -> str:
        """Qué capítulo o apartado se abre."""
        if typed_note:
            asked = remarks.home(typed_note["parte"])
        elif not asked and sums:
            asked = "valoracion"
        can = [*shown, *(["exportar"] if a.status == agents.DONE else [])]
        can += ["documentos", "notas", "actualizar", "otra-ia"] if done else []
        can += ["historial"] if past > 1 else []
        return asked if asked in can else shown[0] if shown else ""

    def criteria_of(
        user: User, a: Analysis, sources: list[AnalysisSource], settings: ai.Settings | None
    ) -> dict[str, Any]:
        """Los ajustes con los que se hizo un análisis y, si hoy son otros, qué se puede hacer."""
        waiting = a.status == agents.DRAFT and "criterios" not in a.steps
        used = user.criteria if waiting else a.steps.get("criterios") or {}
        ready = a.status == agents.DONE and used != user.criteria
        now = criteria.imposed({**a.steps, "criterios": user.criteria}) if ready else {}
        return {
            "used": used, "used_lines": criteria.lines(used), "caution": criteria.CAUTION,
            "mixed": criteria.mixed(a.steps), "differs": ready,
            "preview": urlencode({k: i18n.decimals(v.replace(".", ",")) for k, v in now.items()}),
            "criteria_cost": agents.likely(
                settings, studies.length(sources), len(studies.LAST["valoracion"]) + 1,
            ) if ready and settings else None,
        }

    def metal_control(
        x: valuation.Inputs | valuation.Oil, limits: tuple[Decimal, Decimal]
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Mínimo, máximo y paso del mando. El precio propuesto cae justo en una posición."""
        step = Decimal(1).scaleb(x.price.adjusted() - 2)
        return x.price - (x.price - limits[0]) // step * step, limits[1], step

    def shown_language(a: Analysis) -> str:
        """El de la pantalla si la portada está en él; si no, el del análisis."""
        return i18n.language() if report.build(a, i18n.language()) else a.language

    def front_page(a: Analysis, settings: ai.Settings | None, example: bool) -> dict:
        """La portada, y lo que cuesta escribirla o traducirla si falta."""
        full = report.build(
            a, shown_language(a), bare=True) if a.status == agents.DONE else None
        built = full if full and full.p else None  # sin portada, solo lo que calcula el programa
        x = report.inputs(a) if full and full.curve else None
        ready = settings if a.status == agents.DONE and not example else None
        translation = a.steps.get("traduccion") or {}
        done, whole = "portada" in translation, brief.ready(a, brief.other(a.language))
        return {
            "whole": whole, "whole_cost": brief.cost_of_translating_whole(ready, a)
            if ready and not whole else None,
            "report": built, "r": full, "tax": x.tax if x else None, "translated": done,
            "metal_control": metal_control(x, full.limits) if full and full.limits and x
            else None,
            "write_cost": brief.cost_of_writing(ready, a)
            if ready and (built is None or built.outdated) else None,
            "translate_cost": brief.cost_of_translating(ready, a)
            if ready and "portada" in a.steps and not done else None,
        }

    def example_data() -> tuple[Analysis, list[AnalysisSource]]:
        data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        analysis = Analysis(
            company=data["company"], share_price=Decimal(data["share_price"]),
            currency=data["currency"], fx=Decimal(data["fx"]), status=agents.DONE,
            language="es", updates=0, steps=data["steps"],
            created_at=datetime.fromisoformat(data["created_at"]),
        )
        sources = [
            AnalysisSource(
                title=s["title"], url=s["url"], dated=date.fromisoformat(s["dated"]), body="",
                carried=False,
            ) for s in data["sources"]
        ]
        return analysis, sources

    def any_analysis(
        session: Session, user: User, key: str
    ) -> tuple[Analysis, list[AnalysisSource]]:
        """Uno del usuario o, con «ejemplo», el que trae la aplicación."""
        if key == "ejemplo":
            return example_data()
        if not key.isdecimal() or len(key) > 9:
            raise HTTPException(404)
        analysis = own_analysis(session, user, int(key))
        return analysis, agents.sources_of(session, analysis)

    @app.get("/analisis/{key}/curva")
    def analysis_curve(
        request: Request, key: str, metal: float = Query(gt=0, le=1_000_000),
        coste: float = Query(0, ge=-90, le=300), impuesto: float = Query(ge=0, lt=100),
        ancho: int = Query(900, ge=300, le=1600), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """El gráfico del caso base con otros supuestos. No guarda ni envía nada."""
        analysis, _ = any_analysis(session, user, key)
        x = report.inputs(analysis)
        if x is None:
            raise HTTPException(404)
        factor = 1 + Decimal(str(coste)) / 100
        language = shown_language(analysis)
        moved = replace(
            valuation.at(x, Decimal(str(metal))), tax=Decimal(str(impuesto)),
            cost=tuple(c * factor for c in x.cost),
        )
        return templates.TemplateResponse(request, "curva.html", {
            "c": report.curve(moved, report.bounds(x), ancho), "currency": analysis.currency,
            "language": language,
            "t": report.texts(language, agents.is_oil(analysis.steps)),
        })

    @app.get("/analisis/{key}/informe")
    def analysis_report(
        request: Request, key: str, idioma: str = Query("", max_length=2),
        tipo: str = Query("resumen", max_length=8), notas: str = Query("", max_length=1),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """El informe en blanco, para guardarlo en PDF desde el navegador: resumen o completo."""
        analysis, sources = any_analysis(session, user, key)
        here = f"/analisis/{key}"
        if analysis.status != agents.DONE:
            return RedirectResponse(here, 303)
        language = idioma if idioma in brief.LANGUAGES else analysis.language
        if tipo == "completo":
            return whole_report(
                request, session, analysis, sources, language, here, annex(user, analysis, notas))
        built = report.build(analysis, language, 700)
        if built is None:
            return back(request, here, "Ese informe no está preparado en ese idioma.", False)
        return page(
            request, "informe_analisis.html", r=built, sources=sources, back=here,
            contraste=contrasts(session, analysis), **criteria_used(analysis),
            **in_words(analysis, built.p, language, annex(user, analysis, notas)),
        )

    def annex(user: User, a: Analysis, wanted: str) -> remarks.Own | None:
        """Las notas de la persona, solo si ha marcado que salgan en el informe."""
        session = object_session(a)
        return remarks.Own(remarks.of(session, user, a)) if wanted and session else None

    def in_words(
        a: Analysis, front: dict[str, Any] | None, language: str, own: remarks.Own | None
    ) -> dict[str, Any]:
        """El semáforo y las notas en el idioma del informe, que puede no ser el de la pantalla."""
        screen = i18n.language()
        i18n.use(language)
        try:
            # `Markup` y `escape` evitan que la plantilla los traduzca otra vez.
            return {
                "lights": [
                    chapters.Chapter(escape(i18n.tr(c.name)), c.tone, escape(i18n.tr(c.text)))
                    for c in chapters.build(a, front).values()
                ],
                "own_title": escape(i18n.tr("Notas del lector")),
                "said": [
                    (escape(i18n.tr(title)), [(escape(i18n.tr(name)), body) for name, body in rows])
                    for title, rows in own.lines(a.currency)
                ] if own else [],
            }
        finally:
            i18n.use(screen)

    def criteria_used(a: Analysis) -> dict[str, Any]:
        used = a.steps.get("criterios") or {}
        return {
            "used": used, "used_lines": criteria.lines(used), "caution": criteria.CAUTION,
            "mixed": criteria.mixed(a.steps),
        }

    def whole_report(
        request: Request, session: Session, analysis: Analysis, sources: list[AnalysisSource],
        language: str, here: str, own: remarks.Own | None,
    ) -> Response:
        """Todo lo que enseña la pantalla, desplegado. No necesita la portada."""
        if not brief.ready(analysis, language):
            return back(request, here, "Ese informe no está preparado en ese idioma.", False)
        # Los botones van en el idioma de la pantalla; el informe, en el que se ha pedido.
        # `Markup` evita que la plantilla los traduzca otra vez; son textos fijos.
        tools = [Markup(i18n.tr(x)) for x in (
            "Guardar en PDF",
            "En la ventana que se abre, elige «Guardar como PDF» como impresora.",
            "Volver al análisis",
        )]
        i18n.use(language)
        a = brief.in_language(analysis, language)
        oil = agents.is_oil(a.steps)
        cases: dict[str, dict[str, Any]] = {}
        grid = []
        for name in agents.SCENARIOS if "valoracion" in a.steps else ():
            try:
                x = valuation.read(agents.scenario_inputs(a, name))
            except valuation.ValuationError as exc:
                cases[name] = {"problem": str(exc)}
                continue
            cases[name] = {
                "x": x, "r": valuation.value(x), "implied": valuation.implied_price(x),
                "fields": {k: i18n.decimals(v) for k, v in valuation.write(x).items()},
            }
            if name == "base":
                grid = valuation.grid(x)
        built = report.build(analysis, language, 700, bare=True)
        return page(
            request, "informe_completo.html", r=report.build(a, language, 700, bare=True), a=a,
            sources=sources, back=here, tools=tools, contraste=contrasts(session, a), oil=oil,
            roles=agents.team(oil, agents.is_venture(a.steps)), scenarios=agents.SCENARIOS,
            labels=valuation.labels(oil), groups=valuation.OIL_GROUPS if oil else valuation.GROUPS,
            left=brief.failed(analysis) if language != analysis.language else 0,
            cases=cases, grid=grid, steps=valuation.STEPS, top=studies.summary(a),
            diff=studies.compare(a), base=a.steps.get("base"), update=a.updates > 0,
            **criteria_used(a), **in_words(a, built.p if built else None, language, own),
        )

    def commission(
        request: Request, user: User, session: Session, analysis_id: int, work, to: str
    ) -> Response:
        """Hace un encargo suelto sobre un análisis terminado. El coste está junto al botón."""
        analysis = own_analysis(session, user, analysis_id)
        here = f"/analisis/{analysis.id}"
        settings, problem = connection(user, analysis)
        if settings is None:
            return back(request, here, problem or "La conexión con la IA está apagada.", False)
        if analysis.status != agents.DONE:
            return back(request, here, "El análisis no está terminado.", False)
        try:
            brief.alone(work, session, analysis, settings)
        except ai.AIError as exc:
            return back(request, here, str(exc), False)
        return RedirectResponse(here + to, 303)

    @app.post("/analisis/{analysis_id}/portada")
    def write_front_page(
        request: Request, analysis_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        return commission(request, user, session, analysis_id, brief.write, "")

    @app.post("/analisis/{analysis_id}/traducir")
    def translate_front_page(
        request: Request, analysis_id: int, tipo: str = Form("resumen", max_length=8),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        analysis = own_analysis(session, user, analysis_id)
        language = brief.other(analysis.language)
        to = f"/informe?idioma={language}"
        if tipo == "completo":
            to += "&tipo=completo"
            if brief.ready(analysis, language):  # se paga una sola vez
                return RedirectResponse(f"/analisis/{analysis.id}{to}", 303)
            return commission(request, user, session, analysis_id, brief.translate_whole, to)
        if "portada" not in analysis.steps:
            here = f"/analisis/{analysis.id}"
            return back(request, here, "Primero hace falta la portada.", False)
        if "portada" in (analysis.steps.get("traduccion") or {}):  # se paga una sola vez
            return RedirectResponse(f"/analisis/{analysis.id}{to}", 303)
        return commission(request, user, session, analysis_id, brief.translate, to)

    def residence_data() -> dict:
        return {"countries": tax.COUNTRIES, "zones": tax_zones.ZONES}

    def settings_data(session: Session, user: User, everything: bool = False) -> dict:
        """Claves y consumo. Las claves, solo para quien las administra."""
        month = datetime.now(TIMEZONE).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        manages = connections.manages(session, user)
        slot = connections.next_slot(session) if manages else None
        return {
            "new_ai": connections.describe(connections.another(slot), user) if slot else None,
            "copies": copies.status(date.today()) if manages else None,
            "manages": manages, "writable": keys.writable(), "broken": manages and keys.broken(),
            "connections": connections.overview(user) if manages else [],
            "groups": connections.GROUPS,
            "eodhd": quotes.checked() if manages else None,
            "canada": quotes.tried() if manages else None,
            "everything": everything, "month": month, "old_step": usage.OLD,
            "usage": usage.overview(session, user.id, None if everything else month),
            "step_names": STEP_NAMES, **residence_data(),
        }

    @app.get("/ajustes")
    def show_settings(
        request: Request, consumo: str = Query("mes", max_length=5),
        abrir: str = Query("", max_length=10),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        return page(
            request, "ajustes.html", user=user, unfold=abrir,
            **settings_data(session, user, consumo == "todo"),
        )

    @app.post("/ajustes")
    def save_settings(
        request: Request, idioma: str = Form(max_length=2), analisis: str = Form("", max_length=2),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        if idioma not in i18n.LANGUAGES or analisis not in ("", *brief.LANGUAGES):
            return back(request, "/ajustes", "Elige un idioma de la lista.", False)
        user.interface, user.language = idioma, analisis or None
        session.commit()
        request.session["language"] = idioma
        return back(request, "/ajustes", "Ajustes guardados.")

    def criteria_page(
        request: Request, session: Session, user: User, values: dict[str, str], problem: str = "",
    ) -> Response:
        return page(
            request, "analisis_ajustes.html", user=user, values=values, problem=problem,
            rates=criteria.RATES, metals=criteria.METALS, caution=criteria.CAUTION,
            units={key: criteria.unit(key) for key in criteria.METALS}, longest=criteria.LONGEST,
            spots=market.spots(session, date.today()),
        )

    @app.get("/ajustes/analisis")
    def show_criteria(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Los ajustes de esta persona para sus análisis."""
        return criteria_page(request, session, user, criteria.typed(user.criteria))

    @app.post("/ajustes/analisis")
    async def save_criteria(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        form = {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
        if form.get("accion") == "quitar":
            form = {}
        try:
            user.criteria = criteria.read(form)
        except criteria.CriteriaError as exc:
            return criteria_page(request, session, user, form, str(exc))
        session.commit()
        return back(
            request, "/ajustes/analisis", "Ajustes guardados." if user.criteria
            else "Sin ajustes propios: la IA propone todos los supuestos.",
        )

    @app.post("/ajustes/residencia")
    def save_residence(
        request: Request, pais: str = Form(max_length=2), zona: str = Form("", max_length=10),
        volver: str = Form("/ajustes", max_length=20),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        to = "/fiscalidad" if volver == "/fiscalidad" else "/ajustes"
        if pais not in tax.COUNTRIES or (zona and zona not in tax_zones.ZONES):
            raise HTTPException(400)
        if pais == tax.SPAIN and not zona:
            return back(request, to, "Elige también tu zona fiscal en España.", False)
        user.tax_country, user.tax_region = pais, zona if pais == tax.SPAIN else None
        session.commit()
        return back(request, to, "Residencia fiscal guardada.")

    @app.post("/ajustes/claves/{key}")
    async def save_keys(
        request: Request, key: str, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Guarda una conexión. El formulario se lee a mano: ningún error repite la clave."""
        service = connections.find(session, key)
        if service is None or service.page or not connections.manages(session, user):
            raise HTTPException(404)
        data = await request.form()
        typed = {k: v for k, v in data.items() if isinstance(v, str)}
        problem = wrong_password(
            user.email, user, typed.get("password", "")[:200], "La contraseña no es correcta."
        )
        try:
            if problem:
                raise connections.ConnectionProblem(problem)
            if typed.get("accion") == "olvidar":
                keys.forget(service.names)
                text = f"{service.title}: vuelve a usarse lo que haya en .env."
            elif typed.get("accion") == "quitar" and service.slot:
                # Vacíos y no olvidados: así no vuelve lo de .env ni se repite su número.
                keys.save(dict.fromkeys(service.names, ""))
                text = f"{service.title}: quitada de la lista. Sus análisis se conservan."
            else:
                keys.save(connections.change(service, typed, user))
                service = connections.find(session, key) or service  # ya con el nombre del modelo
                text = f"{service.title}: guardado. Ya se usa, sin reiniciar nada."
        except (connections.ConnectionProblem, keys.KeysError) as exc:
            # Se vuelve a enseñar lo escrito, menos las claves.
            shown = {f.name for f in service.fields if not f.secret}
            return page(
                request, "ajustes.html", user=user, **settings_data(session, user),
                flash={"text": f"{service.title}: {exc}", "ok": False}, opened=key, reason=str(exc),
                typed={k: v[:300] for k, v in typed.items() if k in shown},
            )
        return back(request, "/ajustes", text)

    @app.post("/ajustes/eodhd/comprobar")
    def check_eodhd(
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """Qué bolsas cubre el plan de EODHD. Siempre pregunta por las mismas compañías."""
        if not connections.manages(session, user) or not quotes.configured():
            raise HTTPException(404)
        quotes.check(date.today())
        return RedirectResponse("/ajustes#eodhd", 303)

    @app.post("/ajustes/eodhd/canada")
    def try_eodhd(
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """Con cuánto retraso llega Canadá. Siempre pregunta por las mismas compañías."""
        if not connections.manages(session, user) or not quotes.configured():
            raise HTTPException(404)
        quotes.try_canada(datetime.now(UTC))
        return RedirectResponse("/ajustes#eodhd", 303)

    @app.get("/analisis/ejemplo")
    def example_analysis(
        request: Request, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        analysis, sources = example_data()
        return analysis_page(request, user, session, analysis, sources, True)

    @app.get("/analisis/{analysis_id}")
    def show_analysis(
        request: Request, analysis_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        analysis = own_analysis(session, user, analysis_id)
        return analysis_page(
            request, user, session, analysis, agents.sources_of(session, analysis), False
        )

    def own_document(
        session: Session, user: User, analysis_id: int, source_id: int
    ) -> tuple[Analysis, AnalysisSource]:
        analysis = own_analysis(session, user, analysis_id)
        source = session.get(AnalysisSource, source_id)
        if source is None or source.analysis_id != analysis.id:
            raise HTTPException(404)
        return analysis, source

    @app.get("/analisis/{analysis_id}/documentos/{source_id}")
    def show_document(
        request: Request, analysis_id: int, source_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        analysis, source = own_document(session, user, analysis_id, source_id)
        copy = papers.copy_of(session, source)
        return page(
            request, "documento.html", user=user, a=analysis, d=source,
            pieces=papers.pieces(source), pdf=copy is not None and copy.kind == "pdf",
            whole=copy.body.decode() if copy and copy.kind == "txt" else "",
            file=f"/analisis/{analysis.id}/documentos/{source.id}/archivo",
        )

    @app.get("/analisis/{analysis_id}/documentos/{source_id}/archivo")
    def document_file(
        analysis_id: int, source_id: int, descargar: bool = False,
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        """El PDF guardado. El texto de una web se enseña en su página, nunca como archivo."""
        source = own_document(session, user, analysis_id, source_id)[1]
        copy = papers.copy_of(session, source)
        if copy is None or copy.kind != "pdf":
            raise HTTPException(404)
        name = quote(f"{source.title[:100]}.pdf", safe="")
        return Response(copy.body, media_type="application/pdf", headers={
            "Content-Disposition":
                f"{'attachment' if descargar else 'inline'}; filename*=UTF-8''{name}",
        })

    @app.post("/analisis/{analysis_id}/notas/{part}")
    async def save_note(
        request: Request, analysis_id: int, part: str, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Guarda lo que la persona escribe en un capítulo. No sale del equipo."""
        analysis = own_analysis(session, user, analysis_id)
        if part not in remarks.WRITABLE or analysis.status != agents.DONE:
            raise HTTPException(404)
        form = await request.form()
        try:
            kept = remarks.write(session, user, analysis, part, form)
        except manual.ManualError as exc:
            # Se enseña otra vez lo escrito: no se pierde por un número mal puesto.
            typed = {k: str(form.get(k) or "") for k in ("texto", "cambio", "valor", "postura")}
            return analysis_page(
                request, user, session, analysis, agents.sources_of(session, analysis), False,
                {**typed, "parte": part, "problema": str(exc)},
            )
        return back(
            request, f"/analisis/{analysis.id}?parte={remarks.home(part)}"
            f"#{'tu-conclusion' if part == remarks.CONCLUSION else f'nota-{part}'}",
            "Nota guardada." if kept else "Nota borrada.",
        )

    @app.post("/analisis/{analysis_id}/enviar")
    def send_analysis(
        request: Request, analysis_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        analysis = own_analysis(session, user, analysis_id)
        here = f"/analisis/{analysis.id}"
        settings, problem = connection(user, analysis)
        if settings is None:
            return back(request, here, problem or "La conexión con la IA está apagada.", False)
        if analysis.status == agents.DONE:
            return RedirectResponse(here, 303)
        if agents.start(session, analysis, settings) is None:
            return back(request, here, "Ya hay un análisis en marcha. Espera a que termine.", False)
        return RedirectResponse(here, 303)

    @app.post("/analisis/{analysis_id}/buscar")
    def search_again(
        request: Request, analysis_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Repite la búsqueda que no dio nada. El coste está junto al botón."""
        analysis = own_analysis(session, user, analysis_id)
        here = f"/analisis/{analysis.id}"
        settings, problem = connection(user, analysis)
        if settings is None or ai.searcher(settings) is None:
            return back(request, here, problem or "La búsqueda está apagada.", False)
        if analysis.status != agents.FAILED or not gather.stuck(
            analysis, agents.sources_of(session, analysis)
        ):
            return RedirectResponse(here, 303)
        if agents.busy(session):
            return back(request, here, "Ya hay un análisis en marcha. Espera a que termine.", False)
        analysis.steps = {k: v for k, v in analysis.steps.items() if k != "fuentes"}
        session.commit()
        agents.start(session, analysis, settings)
        return RedirectResponse(here, 303)

    @app.post("/analisis/{analysis_id}/borrar")
    def delete_analysis(
        request: Request, analysis_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        analysis = own_analysis(session, user, analysis_id)
        if analysis.status == agents.RUNNING and agents.busy(session):
            return back(
                request, f"/analisis/{analysis.id}", "Espera a que termine para borrarlo.", False
            )
        papers.remove(session, analysis)
        return back(request, "/analisis", "Análisis y documentos borrados.")

    @app.post("/noticias/actualizar")
    def update_news(request: Request, user: User = Depends(current_user)):
        if sec.contact() is None and not wires.configured():
            return back(request, "/seguimiento", "Las fuentes de noticias están apagadas.", False)
        reading = wires.start(asked=True)
        if sec.contact() and sec.start():
            return RedirectResponse("/seguimiento", 303)
        if reading is None:
            return back(
                request, "/seguimiento", "Las noticias ya están al día o se están descargando."
            )
        return back(
            request, "/seguimiento", "Buscando noticias. Vuelve a abrir esta pantalla en un minuto."
        )

    def filing_named(session: Session, accession: str) -> tuple[SecFiling, str]:
        """Un documento público y el nombre de su compañía."""
        filing = session.get(SecFiling, accession)
        if filing is None or filing.form not in sec.NEWS:
            raise HTTPException(404)
        company = companies.catalog().get(filing.company_key)
        return filing, company.name if company else filing.company_key

    @app.get("/noticias/{accession}")
    def show_note(
        request: Request, accession: str, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        filing, name = filing_named(session, accession)
        settings, problem = connection(user)
        return page(
            request, "noticia.html", user=user, n=filing, company=name, s=settings,
            problem=problem,
            maximum=notes.estimate(settings, name, filing) if settings else None,
            reviews=list(session.scalars(
                select(NoteReview).where(
                    NoteReview.user_id == user.id, NoteReview.accession == accession
                ).order_by(NoteReview.id.desc())
            )),
        )

    @app.post("/noticias/{accession}/analizar")
    def review_note(
        request: Request, accession: str, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        filing, name = filing_named(session, accession)
        here = f"/noticias/{filing.accession}"
        settings, problem = connection(user)
        if settings is None:
            return back(request, here, problem or "La conexión con la IA está apagada.", False)
        if not filing.body:
            return back(request, here, "Esta nota no tiene texto que analizar.", False)
        try:
            notes.review(session, user, filing, name, settings)
        except ai.AIError as exc:
            return back(request, here, str(exc), False)
        return RedirectResponse(here, 303)

    @app.post("/noticias/lecturas/{review_id}/borrar")
    def delete_review(
        request: Request, review_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        review = session.get(NoteReview, review_id)
        if review is None or review.user_id != user.id:
            raise HTTPException(404)
        accession = review.accession
        session.delete(review)
        session.commit()
        return back(request, f"/noticias/{accession}", "Lectura borrada.")

    def open_study(
        session: Session, user: User, path: str
    ) -> tuple[Analysis | None, list[AnalysisSource]]:
        """El análisis que hay en esa pantalla, si está terminado."""
        head, _, key = path.partition("/analisis/")
        if head or not (key == "ejemplo" or key.isdecimal()):
            return None, []
        found, sources = any_analysis(session, user, key)
        return (found, sources) if found.status == agents.DONE else (None, [])

    @app.get("/guia")
    def show_guide(request: Request, user: User = Depends(current_user)):
        """La ayuda, igual para todos. No lee ni envía nada de quien la abre."""
        found = handbook.sections(i18n.language())
        first = next(i for i, s in enumerate(found) if s.path)
        last = max(i for i, s in enumerate(found) if s.path) + 1
        return page(request, "guia.html", user=user, groups=[
            ("Para empezar", found[:first]), ("Las pantallas", found[first:last]),
            ("Para consultar", found[last:]),
        ])

    @app.get("/ayuda")
    def help_state(
        pantalla: str = Query("", max_length=300), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        """Con quién se hablaría y qué se enviaría desde esa pantalla. No envía nada."""
        ais, problem = chat_ais(user)
        if not ais:
            return {"activa": False, "problema": i18n.tr(problem) if problem else ""}
        study, sources = open_study(session, user, pantalla)
        blank = assistant.Question(pregunta="", pantalla=pantalla)

        alone = assistant.build(blank, None).size
        whole = assistant.build(blank, assistant.study(study, sources)).size if study else 0
        names = [ai.model_name(s.model) for s in ais.values()]

        def cost(s: ai.Settings, size: int) -> str:
            value = assistant.cost(s, size)
            return number(value, 2 if value >= Decimal("0.1") or not value else 3)

        return {
            "activa": True, "compania": study.company if study else None,
            "ias": [{
                "ia": key, "proveedor": i18n.tr(s.name), "servidor": s.host, "local": s.local,
                # Dos con el mismo modelo se distinguen por su servidor.
                "nombre": name if names.count(name) == 1 else f"{name}, {s.host}",
                "coste": cost(s, alone), "coste_analisis": cost(s, whole) if study else None,
            } for (key, s), name in zip(ais.items(), names, strict=True)],
        }

    @app.post("/ayuda")
    def help_answer(
        question: assistant.Question, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        ais, problem = chat_ais(user)
        settings = ais.get(question.ia)
        study, sources = open_study(session, user, question.pantalla) if question.incluir else (
            None, [])
        try:
            if settings is None:
                # No se cambia a otra sin decirlo: la pregunta iría a otro proveedor.
                raise ai.AIError("Esa IA no está conectada." if ais else (
                    problem or "La conexión con la IA está apagada."))
            found = assistant.ask(session, user, settings, question, study, sources)
        except (assistant.Refused, ai.AIError) as exc:
            return JSONResponse({"error": i18n.tr(str(exc))}, 400)
        return found | {
            "coste": number(found["coste"], 3),
            "pantallas": [
                {"ir": x, "nombre": i18n.tr(assistant.SCREENS[x])} for x in found["pantallas"]
            ],
        }

    @app.get("/alertas")
    def show_alerts(
        request: Request, tipo: str = Query("", max_length=10),
        para: str = Query("", max_length=110), user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        today = date.today()
        alerts.ensure_standard(session, user, today)
        session.commit()
        world = alerts.World(session, user, today)
        quotes = world.quotes
        asked = world.quote(para) if para else None
        if asked and asked.target not in {*world.series, *(q.target for q in quotes)}:
            quotes = [asked, *quotes]
        kind = tipo if tipo in alerts.KINDS else ""
        return page(
            request, "alertas.html", user=user, items=alerts.latest(session, user, kind),
            kind=kind, names=alerts.KINDS, links=world.links, mine=world.names,
            rules=[
                (r, alerts.explain(r, alerts.target_name(world, r.target)),
                 world.quote(r.target) if r.kind == alerts.LEVEL else None)
                for r in alerts.rules(session, user)
            ],
            quotes=quotes, series=[q for q in world.series.values() if not q.points],
            rates=[q for q in world.series.values() if q.points], para=para, asked=asked,
            coverage=alerts.coverage(world), checked=alerts.checked_at, today=today,
            groups=[
                (label, prefix, [
                    e.name for e in world.portfolio.groups[label]
                    if e.name not in alerts.NOT_A_GROUP
                ]) for prefix, label in alerts.GROUPS.items()
            ],
        )

    @app.get("/alertas/nuevas")
    def new_alerts(user: User = Depends(current_user), session: Session = Depends(get_session)):
        """Lo que pregunta cada minuto la campana."""
        found = alerts.new(session, user, 1)
        return JSONResponse({
            "count": alerts.unread(session, user),
            "last": {
                "id": found[0].id, "title": i18n.tr(alerts.tell(found[0]).title),
            } if found else None,
        })

    def limit(raw: str, kind: str) -> Decimal:
        value = manual.number(raw, "Límite")
        if kind != alerts.LEVEL and value <= 0:
            raise manual.ManualError("El límite tiene que ser mayor que cero.")
        if kind == alerts.WEIGHT and value > 100:
            raise manual.ManualError("El peso no puede pasar del 100 %.")
        if abs(value) >= 10**12:
            raise manual.ManualError("Ese límite es demasiado grande.")
        return value

    @app.post("/alertas")
    def add_rule(
        request: Request, tipo: str = Form(max_length=10), para: str = Form(max_length=110),
        valor: str = Form(max_length=40), lado: str = Form("", max_length=5),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        today = date.today()
        world = alerts.World(session, user, today)
        quote_now = None
        if tipo == alerts.WEIGHT:
            valid = any(
                para == prefix + e.name
                for prefix, group in alerts.GROUPS.items() for e in world.portfolio.groups[group]
            )
        else:
            quote_now = world.quote(para)
            valid = quote_now is not None and (
                lado in (alerts.ABOVE, alerts.BELOW) if tipo == alerts.LEVEL
                else tipo == alerts.MOVE and not quote_now.points
            )
        if not valid:
            raise HTTPException(400)
        try:
            value = limit(valor, tipo)
        except manual.ManualError as exc:
            return back(request, "/alertas#reglas", str(exc), False)
        rule = AlertRule(
            user_id=user.id, kind=tipo, target=para, threshold=value, since=today, state={},
            side=lado if tipo == alerts.LEVEL else "",
        )
        met = tipo == alerts.LEVEL and quote_now is not None and alerts.arm(rule, quote_now, today)
        session.add(rule)
        session.commit()
        return back(
            request, "/alertas#reglas",
            "Regla guardada. Ese nivel ya está superado ahora: te avisaré cuando vuelva a cruzarlo."
            if met else "Regla guardada.",
        )

    @app.post("/alertas/reglas/{rule_id}")
    def change_rule(
        request: Request, rule_id: int, valor: str = Form(max_length=40),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        rule = own_rule(session, user, rule_id)
        if rule.threshold is None:
            raise HTTPException(400)
        try:
            rule.threshold = limit(valor, rule.kind)
        except manual.ManualError as exc:
            return back(request, "/alertas#reglas", str(exc), False)
        rule.state = {}  # se compara desde cero con el límite nuevo
        session.commit()
        return back(request, "/alertas#reglas", "Límite cambiado.")

    @app.post("/alertas/reglas/{rule_id}/estado")
    def switch_rule(
        request: Request, rule_id: int, accion: str = Form(max_length=10),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        rule, today = own_rule(session, user, rule_id), date.today()
        if accion == "apagar":
            rule.enabled = False
            message = "Regla apagada."
        elif accion == "encender":
            alerts.restart(rule, today)
            message = "Regla encendida. Avisa de lo que pase desde hoy."
        elif accion in ("7", "30"):
            rule.snoozed_until = today + timedelta(days=int(accion))
            message = (
                f"Regla silenciada hasta el {i18n.day(rule.snoozed_until)}. "
                "Lo que ocurra quedará en el historial."
            )
        elif accion == "sonar":
            rule.snoozed_until = None
            message = "La regla vuelve a avisar."
        else:
            raise HTTPException(400)
        session.commit()
        return back(request, "/alertas#reglas", message)

    @app.post("/alertas/reglas/{rule_id}/oir")
    def unmute_company(
        request: Request, rule_id: int, clave: str = Form(max_length=110),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        rule = own_rule(session, user, rule_id)
        rule.muted = [k for k in rule.muted if k != clave]
        session.commit()
        return back(request, "/alertas#reglas", "Volverás a recibir esos avisos.")

    @app.post("/alertas/reglas/{rule_id}/borrar")
    def delete_rule(
        request: Request, rule_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        rule = own_rule(session, user, rule_id)
        if rule.standard:
            raise HTTPException(400)
        session.delete(rule)
        session.commit()
        return back(request, "/alertas#reglas", "Regla borrada. Sus avisos siguen en el historial.")

    @app.post("/alertas/leidas")
    def read_alerts(
        request: Request, hasta: int = Form(ge=0, le=2**31 - 1),
        user: User = Depends(current_user), session: Session = Depends(get_session),
    ):
        alerts.read_all(session, user, hasta)
        session.commit()
        return RedirectResponse("/alertas", 303)

    @app.post("/alertas/{alert_id}/leida")
    def read_alert(
        alert_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        found = own_alert(session, user, alert_id)
        found.read_at = found.read_at or datetime.now(UTC)
        session.commit()
        return RedirectResponse("/alertas", 303)

    @app.post("/alertas/{alert_id}/silenciar")
    def mute_company(
        request: Request, alert_id: int, user: User = Depends(current_user),
        session: Session = Depends(get_session),
    ):
        found = own_alert(session, user, alert_id)
        rule = session.get(AlertRule, found.rule_id or 0)
        if rule is None:
            return back(request, "/alertas", "La regla de ese aviso ya no existe.", False)
        if found.subject not in rule.muted:
            rule.muted = [*rule.muted, found.subject]
        found.read_at = found.read_at or datetime.now(UTC)
        session.commit()
        return back(
            request, "/alertas",
            f"No habrá más avisos de {found.facts['name']} con esa regla. "
            "Puedes deshacerlo en «Reglas».",
        )

    return app
