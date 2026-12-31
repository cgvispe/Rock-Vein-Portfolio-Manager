"""Posiciones de los fondos en los futuros de metales de Nueva York, según la CFTC de EE. UU.

Aprobado por el responsable el 31/12/2026. Informe «Disaggregated», solo futuros: datos de dominio
público, sin clave, con una petición igual para todos los usuarios.
"""

from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .market_sources import Rows, SourceError, _get, store
from .models import MarketPoint

SOURCE = "CFTC, supervisor de futuros de EE. UU."
METALS = {  # código del contrato, clave y nombre
    "088691": ("oro", "Oro"), "084691": ("plata", "Plata"), "085692": ("cobre", "Cobre"),
    "076651": ("platino", "Platino"), "075651": ("paladio", "Paladio"),
    "189691": ("litio", "Litio"),
}
FIELDS = {  # «managed money»: los fondos
    "m_money_positions_long_all": "sube", "m_money_positions_short_all": "baja",
    "open_interest_all": "total",
}
URL = (
    "https://publicreporting.cftc.gov/resource/72hh-3qpy.json?$limit=5000"
    "&$select=cftc_contract_market_code,report_date_as_yyyy_mm_dd," + ",".join(FIELDS)
    + "&$where=cftc_contract_market_code in(" + ",".join(f"'{x}'" for x in METALS)
    + ") and report_date_as_yyyy_mm_dd >= '{}'"
)
YEAR = timedelta(days=366)


def key(metal: str, what: str) -> str:
    return f"cot_{metal}_{what}"


def parse(data: object) -> Rows:
    out: Rows = []
    try:
        for x in data:  # type: ignore[attr-defined]
            metal = METALS[x["cftc_contract_market_code"]][0]
            day = datetime.fromisoformat(x["report_date_as_yyyy_mm_dd"]).date()
            values = {what: float(x[name]) for name, what in FIELDS.items()}
            if min(values.values()) < 0 or values["total"] < max(values["sube"], values["baja"]):
                raise ValueError
            out += [(key(metal, what), day, value) for what, value in values.items()]
    except (KeyError, TypeError, ValueError) as exc:
        raise SourceError("La CFTC ha cambiado el formato de las posiciones.") from exc
    return out


def update(session: Session, today: date) -> None:
    latest = session.scalar(
        select(func.max(MarketPoint.day)).where(MarketPoint.series == key("oro", "total"))
    )
    # Corrige semanas pasadas: se vuelve a pedir el último mes.
    since = today - YEAR if latest is None else latest - timedelta(days=31)
    response = _get(URL.format(since))
    response.raise_for_status()
    rows = parse(response.json())
    if not rows:
        raise SourceError("La CFTC no ha devuelto posiciones.")
    store(session, rows)
