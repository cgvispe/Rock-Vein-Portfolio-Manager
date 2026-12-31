"""Modelo de datos.

Los apuntes (`Entry`) son un registro que solo crece: no se editan ni se borran, se anulan.
Todo cuelga de un usuario para poder separar carteras cuando haya más de uno.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    Double,
    Float,
    ForeignKey,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Amount = Numeric(24, 8)

ENTRY_KINDS = {
    "buy": "Compra",
    "sell": "Venta",
    "dividend": "Dividendo",
    "withholding": "Retención",
    "interest": "Intereses",
    "fee": "Comisión o gasto",
    "deposit": "Ingreso",
    "withdrawal": "Retirada",
    "transfer": "Traspaso de títulos",
    "split": "Desdoblamiento o agrupación",
    "corporate": "Otra operación societaria",
    "fx": "Cambio de divisa",
}


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    base_currency: Mapped[str] = mapped_column(String(3), default="EUR")
    tax_country: Mapped[str] = mapped_column(String(2), default="ES")
    # Clave de `tax_zones.ZONES`. Vacía hasta que la persona la elige: no se supone ninguna.
    tax_region: Mapped[str | None] = mapped_column(String(10))
    # Idioma de las pantallas y de lo que escribe la IA. El segundo, vacío, sigue al primero.
    interface: Mapped[str] = mapped_column(String(2), default="es", server_default="es")
    language: Mapped[str | None] = mapped_column(String(2))
    # Sus ajustes para los análisis, con la forma que les da `criteria.read`. Vacío: sin ajustes.
    criteria: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")

    @property
    def writing(self) -> str:
        """Idioma en el que escribe la IA."""
        return self.language or self.interface


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "name"),
        UniqueConstraint("user_id", "external_ref"),
        CheckConstraint("kind in ('ibkr', 'manual')"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(10))
    external_ref: Mapped[str | None] = mapped_column(String(40))


class Instrument(Base):
    __tablename__ = "instruments"
    __table_args__ = (UniqueConstraint("user_id", "conid"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    symbol: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200), default="")
    exchange: Mapped[str] = mapped_column(String(20), default="")
    currency: Mapped[str] = mapped_column(String(3))
    isin: Mapped[str | None] = mapped_column(String(12))
    conid: Mapped[str | None] = mapped_column(String(20))
    asset_class: Mapped[str] = mapped_column(String(10), default="STK")
    multiplier: Mapped[Decimal] = mapped_column(Amount, default=Decimal(1))
    metal: Mapped[str | None] = mapped_column(String(40))
    stage: Mapped[str | None] = mapped_column(String(40))
    country: Mapped[str | None] = mapped_column(String(60))
    # Vacío: se busca en el catálogo. NO_COMPANY: el usuario ha dicho que no es ninguna de ellas.
    company_key: Mapped[str | None] = mapped_column(String(80))


class ProjectEdit(Base):
    """Corrección del usuario sobre un proyecto del catálogo, o proyecto añadido por él.

    Sustituye al proyecto entero, así que una versión nueva del catálogo nunca pisa lo corregido.
    """

    __tablename__ = "project_edits"
    __table_args__ = (UniqueConstraint("user_id", "company_key", "project_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    company_key: Mapped[str] = mapped_column(String(80))
    project_key: Mapped[str] = mapped_column(String(80))
    hidden: Mapped[bool] = mapped_column(default=False)
    name: Mapped[str] = mapped_column(String(120))
    metals: Mapped[list[str]] = mapped_column(JSON)
    country: Mapped[str] = mapped_column(String(60))
    stage: Mapped[str] = mapped_column(String(40))
    stake: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    source: Mapped[str] = mapped_column(String(500), default="")
    updated_on: Mapped[date]


class ProjectPlace(Base):
    """Dónde está un proyecto, según el usuario o según un documento que encontró la IA.

    Sin coordenadas, se buscó y no se encontró: así no se vuelve a pagar por lo mismo.
    """

    __tablename__ = "project_places"
    __table_args__ = (UniqueConstraint("user_id", "company_key", "project_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    company_key: Mapped[str] = mapped_column(String(80))
    project_key: Mapped[str] = mapped_column(String(80))
    country: Mapped[str] = mapped_column(String(60))  # si el proyecto cambia de país, no vale
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    origin: Mapped[str] = mapped_column(String(4))  # mano o ia
    source: Mapped[str] = mapped_column(String(500), default="")
    quote: Mapped[str] = mapped_column(String(600), default="")
    updated_on: Mapped[date]


class ProjectFact(Base):
    """Un dato de geología, recursos o reservas que la IA copió de un documento oficial.

    La clase «visto» no es un dato: apunta el día de la última búsqueda.
    """

    __tablename__ = "project_facts"
    __table_args__ = (UniqueConstraint("user_id", "company_key", "project_key", "kind"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    company_key: Mapped[str] = mapped_column(String(80))
    project_key: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(8))  # las de `findings`
    country: Mapped[str] = mapped_column(String(60))  # si el proyecto cambia de país, no vale
    value: Mapped[dict] = mapped_column(JSON)
    dated: Mapped[date | None]
    source: Mapped[str] = mapped_column(String(500))
    quote: Mapped[str] = mapped_column(String(900))
    found_on: Mapped[date]


watchlist_items = Table(
    "watchlist_items", Base.metadata,
    Column("watchlist_id", ForeignKey("watchlists.id", ondelete="CASCADE"), primary_key=True),
    Column("watch_id", ForeignKey("watches.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Watchlist(Base):
    """Cartera de seguimiento. La más antigua recibe lo que se sigue sin elegir ninguna."""

    __tablename__ = "watchlists"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    watches: Mapped[list["Watch"]] = relationship(
        secondary=watchlist_items, back_populates="lists"
    )


class Watch(Base):
    """Compañía que el usuario sigue, la tenga o no en cartera.

    La clave es la del catálogo, la de un valor suyo («valor:12») o, si la escribió a mano,
    «libre:» con su mercado y su símbolo. Es una sola, con su nota, aunque esté en varias carteras.
    """

    __tablename__ = "watches"
    __table_args__ = (UniqueConstraint("user_id", "company_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    company_key: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    symbol: Mapped[str] = mapped_column(String(40), default="")
    market: Mapped[str] = mapped_column(String(2), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    lists: Mapped[list[Watchlist]] = relationship(
        secondary=watchlist_items, back_populates="watches", order_by=Watchlist.id,
        lazy="selectin",
    )


class Entry(Base):
    __tablename__ = "entries"
    __table_args__ = (UniqueConstraint("account_id", "external_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    instrument_id: Mapped[int | None] = mapped_column(ForeignKey("instruments.id"))
    kind: Mapped[str] = mapped_column(String(12))
    trade_date: Mapped[date]
    # Con signo: positiva si entran títulos, negativa si salen.
    quantity: Mapped[Decimal] = mapped_column(Amount, default=Decimal(0))
    price: Mapped[Decimal | None] = mapped_column(Amount)
    # Efecto neto en efectivo, con signo y con gastos incluidos.
    amount: Mapped[Decimal] = mapped_column(Amount, default=Decimal(0))
    fees: Mapped[Decimal] = mapped_column(Amount, default=Decimal(0))
    currency: Mapped[str] = mapped_column(String(3))
    source: Mapped[str] = mapped_column(String(10))
    external_id: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str] = mapped_column(Text, default="")
    review: Mapped[str | None] = mapped_column(Text)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    account: Mapped[Account] = relationship()
    instrument: Mapped[Instrument | None] = relationship()


class BrokerPosition(Base):
    """Lo que el bróker dice que tienes a una fecha. Sirve para cuadrar los apuntes."""

    __tablename__ = "broker_positions"
    __table_args__ = (UniqueConstraint("account_id", "report_date", "instrument_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    report_date: Mapped[date]
    quantity: Mapped[Decimal] = mapped_column(Amount)
    cost: Mapped[Decimal | None] = mapped_column(Amount)


class BrokerCash(Base):
    __tablename__ = "broker_cash"
    __table_args__ = (UniqueConstraint("account_id", "report_date", "currency"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    report_date: Mapped[date]
    currency: Mapped[str] = mapped_column(String(3))
    amount: Mapped[Decimal] = mapped_column(Amount)


class BrokerReport(Base):
    """Una fila por cuenta y fecha importada, aunque la cuenta esté vacía."""

    __tablename__ = "broker_reports"
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    report_date: Mapped[date] = mapped_column(primary_key=True)
    has_cash: Mapped[bool]
    # Primer día con operaciones importadas. Vacío en informes guardados antes de registrarlo.
    from_date: Mapped[date | None]


class Price(Base):
    __tablename__ = "prices"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), primary_key=True)
    price_date: Mapped[date] = mapped_column(primary_key=True)
    close: Mapped[Decimal] = mapped_column(Amount)
    source: Mapped[str] = mapped_column(String(10))


class FxRate(Base):
    """Unidades de divisa por un euro, como las publica el BCE."""

    __tablename__ = "fx_rates"
    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    rate_date: Mapped[date] = mapped_column(primary_key=True)
    per_eur: Mapped[Decimal] = mapped_column(Amount)


class MarketPoint(Base):
    """Dato público de mercado, igual para todos los usuarios. Los mensuales, con el día 1."""

    __tablename__ = "market_points"
    series: Mapped[str] = mapped_column(String(20), primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    value: Mapped[float] = mapped_column(Double)


class ImportRun(Base):
    __tablename__ = "import_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    source: Mapped[str] = mapped_column(String(20))
    ok: Mapped[bool]
    summary: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Analysis(Base):
    """Análisis de una compañía hecho por agentes. No dice si está en cartera.

    Si parte de otro, `steps["base"]` guarda una copia de aquel: así se puede borrar el anterior.
    """

    __tablename__ = "analyses"
    __table_args__ = (CheckConstraint("status in ('draft', 'running', 'done', 'failed')"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    company: Mapped[str] = mapped_column(String(120))
    # Como en `Watch`: une los análisis de una compañía. Vacía si se escribió el nombre a mano.
    company_key: Mapped[str] = mapped_column(String(80), default="", server_default="")
    # Actualizaciones seguidas desde el último análisis completo, y la fecha de este.
    updates: Mapped[int] = mapped_column(default=0, server_default="0")
    full_on: Mapped[date | None]
    share_price: Mapped[Decimal] = mapped_column(Amount)
    currency: Mapped[str] = mapped_column(String(3))
    fx: Mapped[Decimal] = mapped_column(Amount)  # unidades de esa divisa por 1 USD
    language: Mapped[str] = mapped_column(String(2), default="es", server_default="es")
    status: Mapped[str] = mapped_column(String(10))
    error: Mapped[str | None] = mapped_column(String(300))
    # Quién lo hizo, para poder comparar análisis de modelos distintos.
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    steps: Mapped[dict] = mapped_column(JSON)
    tokens_in: Mapped[int] = mapped_column(default=0)
    tokens_out: Mapped[int] = mapped_column(default=0)
    cost: Mapped[Decimal] = mapped_column(Amount, default=Decimal(0))  # USD, redondeado al alza
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AiCall(Base):
    """Una petición a la IA: en qué paso, qué consumió y cuánto cuesta como mucho."""

    __tablename__ = "ai_calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # Vacío si no era de un análisis o si se borró.
    analysis_id: Mapped[int | None] = mapped_column(
        ForeignKey("analyses.id", ondelete="SET NULL"), index=True
    )
    step: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    tokens_in: Mapped[int] = mapped_column(default=0, server_default="0")  # con los de la caché
    cache_write: Mapped[int] = mapped_column(default=0, server_default="0")
    cache_read: Mapped[int] = mapped_column(default=0, server_default="0")
    tokens_out: Mapped[int] = mapped_column(default=0, server_default="0")
    searches: Mapped[int] = mapped_column(default=0, server_default="0")
    cost: Mapped[Decimal] = mapped_column(Amount)
    # Se cortó la conexión: el coste es una suposición y no hay tokens.
    uncertain: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AnalysisSource(Base):
    """Documento que aportó el usuario. Se envía al proveedor de IA, salvo los de un análisis
    anterior (`carried`): de esos solo se envían las cifras ya comprobadas."""

    __tablename__ = "analysis_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(500), default="")
    dated: Mapped[date | None]
    body: Mapped[str] = mapped_column(Text)
    carried: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Sin clave ajena: las copias de seguridad guardan `source_copies` aparte y puede faltar alguna.
    copy_id: Mapped[str | None] = mapped_column(String(32), index=True)


class SourceCopy(Base):
    """El documento entero, tal como lo abrió el proveedor de IA. Es público, pero solo se llega
    a él desde un análisis propio. Los análisis que salen de otro comparten la misma copia.

    La identifica un código al azar: un número se repetiría al volver a una copia de seguridad.
    """

    __tablename__ = "source_copies"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(3))  # pdf o txt
    body: Mapped[bytes]


class StudyNote(Base):
    """Lo que escribe la persona sobre un análisis: su conclusión o una nota en un capítulo.

    Va aparte de `Analysis.steps`, que es el trabajo de la IA: así nunca se envía a un proveedor y,
    si algún día se comparten análisis, se sabe de quién es cada cosa.
    """

    __tablename__ = "study_notes"
    __table_args__ = (UniqueConstraint("analysis_id", "user_id", "part"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)  # quien la escribe
    analysis_id: Mapped[int] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    part: Mapped[str] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Solo en la conclusión.
    stance: Mapped[str] = mapped_column(String(20), default="", server_default="")
    value: Mapped[Decimal | None] = mapped_column(Amount)  # por acción, en la divisa del análisis
    change: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Cuándo se escribió. Al pasar a un análisis nuevo se conserva.
    written_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CompanyClose(Base):
    """Último cierre de una compañía del catálogo según EODHD. Sin usuario: se piden todas.

    Los datos que faltan en la última respuesta conservan los de la anterior, con su fecha.
    """

    __tablename__ = "company_closes"
    company_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    code: Mapped[str] = mapped_column(String(2))  # bolsa, según OpenFIGI
    asked_on: Mapped[date]
    outcome: Mapped[str] = mapped_column(String(4))
    price: Mapped[Decimal | None] = mapped_column(Amount)
    day: Mapped[date | None]
    currency: Mapped[str | None] = mapped_column(String(3))
    traded: Mapped[Decimal | None] = mapped_column(Amount)  # al día, media de tres meses
    days: Mapped[int | None]  # con operaciones, de los laborables de esos tres meses
    weekdays: Mapped[int | None]


class Symbol(Base):
    """Valor de la lista pública de OpenFIGI. Sin usuario: es igual para todos."""

    __tablename__ = "symbols"
    code: Mapped[str] = mapped_column(String(2), primary_key=True)  # bolsa, según OpenFIGI
    symbol: Mapped[str] = mapped_column(String(20), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    seen_on: Mapped[date]


class SymbolList(Base):
    """Descarga de una lista. `next` es por dónde seguir si se cortó."""

    __tablename__ = "symbol_lists"
    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), primary_key=True)
    next: Mapped[str | None] = mapped_column(Text)
    started_on: Mapped[date]
    finished_on: Mapped[date | None]


class SecCompany(Base):
    """Compañías del catálogo que presentan documentos en la SEC. Datos públicos, sin usuario."""

    __tablename__ = "sec_companies"
    cik: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    company_key: Mapped[str] = mapped_column(String(80))


class SecAccounts(Base):
    """Últimas cuentas que una compañía del catálogo ha presentado en la SEC. Datos públicos.

    Los importes van en la divisa de sus cuentas. Vacío lo que no declara con etiquetas estándar.
    """

    __tablename__ = "sec_accounts"
    cik: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    company_key: Mapped[str] = mapped_column(String(80), index=True)
    checked_on: Mapped[date]
    currency: Mapped[str] = mapped_column(String(3), default="")
    cash: Mapped[Decimal | None] = mapped_column(Amount)
    cash_on: Mapped[date | None]
    investments: Mapped[Decimal | None] = mapped_column(Amount)  # a corto plazo, ese mismo día
    accession: Mapped[str] = mapped_column(String(20), default="")
    # Al año, con signo: lo que deja la actividad menos lo invertido en minas.
    pace: Mapped[Decimal | None] = mapped_column(Amount)
    invested: Mapped[bool] = mapped_column(default=False)  # `pace` incluye la inversión
    shares: Mapped[Decimal | None] = mapped_column(Amount)
    shares_on: Mapped[date | None]
    shares_before: Mapped[Decimal | None] = mapped_column(Amount)
    shares_before_on: Mapped[date | None]

    @property
    def months(self) -> int | None:
        """Meses que daba la caja desde `cash_on` a ese ritmo. Vacío si no gastaba o no se sabe."""
        if self.cash is None or self.pace is None or self.pace >= 0:
            return None
        return int((self.cash + (self.investments or 0)) / -self.pace * 12)


class CompanyPrice(Base):
    """Última cotización de una compañía del catálogo, o de un fondo de `funds`.

    Sin usuario: se piden todas.
    """

    __tablename__ = "company_prices"
    company_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    market: Mapped[str] = mapped_column(String(2), primary_key=True)
    price: Mapped[Decimal] = mapped_column(Amount)
    day: Mapped[date]
    currency: Mapped[str] = mapped_column(String(3))
    source: Mapped[str] = mapped_column(String(20))
    previous: Mapped[Decimal | None] = mapped_column(Amount)  # cierre del día anterior
    high: Mapped[Decimal | None] = mapped_column(Amount)
    low: Mapped[Decimal | None] = mapped_column(Amount)
    # Cuándo se cruzó ese precio en la bolsa, y cuándo se preguntó por él.
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heard_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # por el canal

    @property
    def change(self) -> Decimal | None:
        """Variación del día, en tanto por uno."""
        return self.price / self.previous - 1 if self.previous else None


class PricePoint(Base):
    """El recorrido de unos días: el último precio real de cada minuto. Igual para todos."""

    __tablename__ = "price_points"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    minute: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    price: Mapped[Decimal] = mapped_column(Amount)


class MetalPrice(Base):
    """Último precio de un metal y el último de la sesión anterior. Igual para todos."""

    __tablename__ = "metal_prices"
    symbol: Mapped[str] = mapped_column(String(3), primary_key=True)
    price: Mapped[Decimal] = mapped_column(Amount)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    previous: Mapped[Decimal | None] = mapped_column(Amount)
    previous_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def change(self) -> Decimal | None:
        return self.price / self.previous - 1 if self.previous else None


class PriceRun(Base):
    __tablename__ = "price_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(20))
    saved: Mapped[int]
    missing: Mapped[int]
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SecDay(Base):
    """Día del índice de la SEC ya leído."""

    __tablename__ = "sec_days"
    day: Mapped[date] = mapped_column(primary_key=True)


class SecRun(Base):
    __tablename__ = "sec_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    new: Mapped[int]
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SecFiling(Base):
    """Documento público de la SEC: una nota de prensa o un formulario de insiders."""

    __tablename__ = "sec_filings"
    accession: Mapped[str] = mapped_column(String(20), primary_key=True)
    company_key: Mapped[str] = mapped_column(String(80), index=True)
    cik: Mapped[int]
    form: Mapped[str] = mapped_column(String(10))
    filed_on: Mapped[date]
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    cut: Mapped[bool]  # el texto guardado no está completo
    topics: Mapped[list[str]] = mapped_column(JSON)


class InsiderTrade(Base):
    __tablename__ = "insider_trades"
    id: Mapped[int] = mapped_column(primary_key=True)
    accession: Mapped[str] = mapped_column(ForeignKey("sec_filings.accession"), index=True)
    person: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(300))
    security: Mapped[str] = mapped_column(String(200))
    trade_date: Mapped[date]
    code: Mapped[str] = mapped_column(String(2))
    acquired: Mapped[bool | None]
    shares: Mapped[Decimal | None] = mapped_column(Amount)
    price: Mapped[Decimal | None] = mapped_column(Amount)
    owned_after: Mapped[Decimal | None] = mapped_column(Amount)
    derivative: Mapped[bool]
    planned: Mapped[bool]  # con un plan de operaciones fijado de antemano (10b5-1)


class NoteReview(Base):
    """Lo que dijo la IA de una nota. Es de un usuario: revela qué le interesó."""

    __tablename__ = "note_reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    accession: Mapped[str] = mapped_column(ForeignKey("sec_filings.accession"), index=True)
    result: Mapped[dict] = mapped_column(JSON)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    cost: Mapped[Decimal] = mapped_column(Amount)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class IdeaSearch(Base):
    """Una búsqueda de ideas, tal como salió ese día. No se corrige: sirve para medir aciertos."""

    __tablename__ = "idea_searches"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    day: Mapped[date]
    rules: Mapped[int]  # versión de las reglas
    filters: Mapped[dict] = mapped_column(JSON)
    ideas: Mapped[list] = mapped_column(JSON)
    apart: Mapped[list] = mapped_column(JSON)  # sin precio de su metal: no comparables
    scores: Mapped[dict] = mapped_column(JSON)  # puntos de todas, elegidas o no
    coverage: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Screen(Base):
    """Búsqueda guardada del screener. `seen` son las compañías que cumplían al darla por vista."""

    __tablename__ = "screens"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    query: Mapped[str] = mapped_column(Text)
    seen: Mapped[list[str]] = mapped_column(JSON)
    seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AlertRule(Base):
    """De qué quiere que se le avise un usuario. `cartera.alerts` dice qué significa cada campo."""

    __tablename__ = "alert_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    # Vacío: todas las compañías en cartera o en seguimiento.
    target: Mapped[str] = mapped_column(String(110), default="")
    side: Mapped[str] = mapped_column(String(5), default="")
    threshold: Mapped[Decimal | None] = mapped_column(Amount)
    # La trae la aplicación: se puede apagar, pero no borrar.
    standard: Mapped[bool] = mapped_column(default=False)
    enabled: Mapped[bool] = mapped_column(default=True)
    snoozed_until: Mapped[date | None]
    # Compañías de las que esta regla no debe avisar.
    muted: Mapped[list[str]] = mapped_column(JSON, default=list)
    # Lo que ya se cumplía la última vez, para avisar solo cuando cambia.
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    # No se avisa de documentos publicados antes de este día.
    since: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Alert(Base):
    """Un aviso. `mark` identifica el hecho: el mismo no se guarda dos veces."""

    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("user_id", "mark"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("alert_rules.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    mark: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(110), default="")  # compañía, metal o país
    facts: Mapped[dict] = mapped_column(JSON)
    day: Mapped[date]  # del dato, no del aviso
    silenced: Mapped[bool] = mapped_column(default=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class WireNote(Base):
    """Titular de una agencia o de la prensa que nombra a una compañía del catálogo.

    Es público y común a todos los usuarios. El texto no se guarda.
    """

    __tablename__ = "wire_notes"
    __table_args__ = (UniqueConstraint("link", "company_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_key: Mapped[str] = mapped_column(String(80), index=True)
    link: Mapped[str] = mapped_column(String(500))
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(40))
    press: Mapped[bool]  # la escribe un periodista, no la compañía
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    @property
    def filed_on(self) -> date:
        return self.published_at.date()


class WireFeed(Base):
    """Cuándo se leyó cada canal de noticias y qué falló."""

    __tablename__ = "wire_feeds"
    key: Mapped[str] = mapped_column(String(20), primary_key=True)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(String(300))


class VideoSearch(Base):
    """La última búsqueda de vídeos de una persona sobre una compañía."""

    __tablename__ = "video_searches"
    __table_args__ = (UniqueConstraint("user_id", "company_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    company_key: Mapped[str] = mapped_column(String(80))
    text: Mapped[str] = mapped_column(String(100))
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # la que fue bien
    error: Mapped[str] = mapped_column(String(300), default="")


class Video(Base):
    """Un vídeo encontrado en YouTube. `newest` y `relevant` son su puesto en cada lista."""

    __tablename__ = "videos"
    __table_args__ = (UniqueConstraint("user_id", "company_key", "youtube_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    company_key: Mapped[str] = mapped_column(String(80))
    youtube_id: Mapped[str] = mapped_column(String(11))
    title: Mapped[str] = mapped_column(String(200))  # vacío: sin datos recientes
    channel: Mapped[str] = mapped_column(String(200))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seconds: Mapped[int | None]  # lo que dura
    newest: Mapped[int | None]
    relevant: Mapped[int | None]
    favorite: Mapped[bool]
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VideoImage(Base):
    """La miniatura de un vídeo, aparte para no leerla con la lista. No entra en las copias."""

    __tablename__ = "video_images"
    video_id: Mapped[int] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), primary_key=True
    )
    body: Mapped[bytes]
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
