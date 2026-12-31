"""El idioma de las pantallas: que no falte ninguna frase y que nada más cambie con él."""

import ast
import re
from pathlib import Path

from cartera import (
    agents,
    ai,
    companies,
    connections,
    degiro,
    funds,
    i18n,
    sec,
    tabs,
    web,
)

HERE = Path(i18n.__file__).parent
WORDS = re.compile(r"[^\W\d_]{2,}[.,:;»]* [«(]?[^\W\d_]|[áéíóúñÁÉÍÓÚÑ]|^ [a-z]+ ")
# Instrucciones para la IA, informe del gestor y mensajes de la terminal: no salen en pantalla.
WHOLE = {"agents.py", "assistant.py", "brief.py", "gather.py", "guidance.py", "i18n.py",
         "jobs.py", "notes.py", "outlook.py", "report.py", "report_company.py",
         "sensitivity.py", "supposition.py", "tax_report.py", "xlsx.py"}


def _message(node: ast.AST) -> str | None:
    """El texto de una frase del código, con `{1}` en cada variable."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out, n = "", 0
        for part in node.values:
            if isinstance(part, ast.Constant):
                out += str(part.value)
            else:
                n += 1
                out += f"{{{n}}}"
        return out
    return None


def messages(source: str) -> list[str]:
    tree, skip, found = ast.parse(source), set(), []
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr):  # documentación
            skip.add(id(node.value))
        if isinstance(node, ast.JoinedStr):
            skip.update(id(x) for x in ast.walk(node) if isinstance(x, ast.Constant))
        if isinstance(node, ast.Call):
            name = ast.unparse(node.func)
            if name.startswith(("log.", "re.", "_rx")) or name in ("text", "CheckConstraint"):
                skip.update(id(x) for x in ast.walk(node) if x is not node)
    for node in ast.walk(tree):
        text = None if id(node) in skip else _message(node)
        if text and WORDS.search(re.sub(r"\{\d\}", "", text)):
            found.append(text)
    return found


# Lo que no es una frase para la persona: valores que se comparan, nombres ajenos y configuración.
NOT_SHOWN = {
    "recuperación", "A precios de hoy y sin descontar lo que se pierde al tratarlo.",
    "ó", "sin XML", "contraseña-inexistente", "La contraseña debe tener al menos 12 caracteres",
    # Solo salen en el informe del gestor, que va en español.
    "Falta la zona fiscal.", "Decreto Foral Legislativo 4/2008", "Norma Foral 33/2013",
    "Norma Foral 13/2013", "Norma Foral 3/2014",
    "Cboe Canada", "NYSE American", "NYSE Arca",
    "SET NULL", "Crude oil, Brent", "Natural gas, Europe", "Natural gas, US",
    # Lo que se busca en los boletines de Cochilco y en la consulta a la CFTC.
    "Iron ore, cfr spot", "Coal, Australian", "(LME Apertura)", "Contado Feriado",
    "Mercantile Exchange (COMEX Cierre)", "Bolsa Shanghai Future Exchange (SHFE",
    "Carbonato de Litio", ") and report_date_as_yyyy_mm_dd >= '{}'",
    "&$where=cftc_contract_market_code in(",
    "atención", "sin datos",  # tonos del semáforo, que se enseñan con un icono
    # Lo que se cuenta a los agentes.
    "Cuentas del programa con los tramos comprobados. Las longitudes son a lo largo del pozo, en "
    "metros, no anchos reales.", "{1} de {2}", "ancho real",
    "Cuentas del programa con los datos comprobados. El caso central se estima cuando no se "
    "publica. Nada de esto está en el valor por acción.", "producción", "no consta", "fracción",
    "quien_calculo_el_tamaño", "tamaño", "tamaño_por_su_probabilidad", "parte_de_la_compañia",
    "Sí: lo que falta es un mínimo. No digas que la caja llega.",
    "con hidrocarburos", "solo la parte de la compañía", "de todos los socios",
    "Cuentas del programa, en millones de USD. No hay reservas ni un estudio económico que "
    "valorar: no hay valor por acción ni se puede decir si está cara o barata.", "sí",
    "Los recursos llevan millones de toneladas, una ley mayor que cero y una participación de "
    "hasta 100.",
    "falta_para_dos_años_con_lo_seguro", "falta_para_dos_años_si_llega_todo",
    "Los importes van en millones de USD y no pueden ser negativos.",
    "Las acciones van en millones y deben ser más de cero.",
    "después", "años_de_produccion_para_recuperar_la_inversion",
    "veces_que_se_paga_el_flujo_del_primer_año",
    "Nos alejamos más de un 20 %: hay que explicar por qué.",
    "Falta la variable DATABASE_URL", "SESSION_SECRET debe tener al menos 32 caracteres",
    "ALLOWED_HOSTS debe indicar el dominio de la aplicación",
    "{1}\n\nResponde solo con un JSON que cumpla este esquema:\n{2}",
    "Payment In Lieu Of Dividends", "Withholding Tax", "Broker Interest Paid",
    "Broker Interest Received", "Bond Interest Paid", "Bond Interest Received", "Other Fees",
    "Commission Adjustments", "($/troy oz)", "Monthly Prices", "Time Period", "Common Stock",
    "Depositary Receipt", "attachment; filename=plantilla-operaciones.csv",
    "attachment; filename=informe-fiscal-{1}.xlsx", "private, max-age=3600",
    # Direcciones de las búsquedas preparadas del screener.
    "attachment; filename=screener.xlsx", "fase=Construcción&tendencia=up&orden=puntos",
    "fase=Producción&respaldo_min=10&orden=respaldo&vista=dinero",
}
HOLES = re.compile(r"\{(\d)(?::\w+)?\}")


def _sections() -> dict[str, dict[str, str]]:
    data = i18n.catalog("en").data
    return {**data["plantillas"], **{k: v for k, v in data.items() if k != "plantillas"}}


def _known(text: str) -> bool:
    book, data = i18n.catalog("en"), i18n.catalog("en").data
    return text in book.exact or text in data["mensajes"] or text in data["trozos"]


def _report(missing: list[str]) -> str:
    return "Sin traducir en data/idiomas/en.json:\n" + "\n".join(missing)


def test_every_template_text_is_translated():
    book, missing = i18n.catalog("en"), []
    for path in sorted((HERE / "templates").glob("*.html")):
        source = path.read_text(encoding="utf-8")
        missing += [
            f"plantillas > {path.name}: {x}" for x in i18n.phrases(path.name, source)
            if book.segment(path.name, x) is None
        ]
        if path.name in i18n.SPANISH_ONLY | i18n.FIXED:
            continue
        # Textos entre comillas dentro de una expresión, que se traducen al dibujarla.
        for code in re.findall(r"\{\{.*?\}\}|\{%.*?%\}", source, re.S):
            missing += [
                f"mensajes o terminos: {x}" for x in re.findall(r'"([^"]*)"', code)
                if (WORDS.search(x) or re.match("[A-ZÁÉÍÓÚ¿][a-záéíóúñ]+$", x))
                and not x.endswith((" ", "(", ".html")) and x not in ENGLISH and not _known(x)
            ]
        # Una palabra suelta en minúscula solo es texto si sale fuera de una etiqueta.
        pieces: list[str] = re.findall(r"\{\{.*?\}\}", source, re.S)
        plain = re.sub(r"\{%.*?%\}", "", source, flags=re.S)
        shape = re.sub(r"\{\{.*?\}\}", "\ue000", plain, flags=re.S)
        outside = re.sub(r"<[^>]*>", lambda m: "\ue001" * m[0].count("\ue000"), shape)
        for mark, code in zip(re.findall("[\ue000\ue001]", outside), pieces, strict=False):
            if mark == "\ue000":
                words = re.findall(r'"([^"]+)" if |else "([^"]+)"', code)
                missing += [f"terminos: {x}" for w in words for x in w
                            if re.search("[^\\W\\d_]{3}", x) and x not in ENGLISH
                            and not _known(x.strip())]
    assert not missing, _report(missing)


# Literales de las plantillas que son código, no texto.
ENGLISH = {"CorporateActions", "Corporate Actions", "pro", "con", "bad", "good"}


def test_every_message_is_translated():
    missing = [
        f"mensajes, de {path.name}: {x}" for path in sorted(HERE.glob("*.py"))
        if path.name not in WHOLE for x in messages(path.read_text(encoding="utf-8"))
        if x not in NOT_SHOWN and x not in sec.TOPICS and x not in dict(degiro.KINDS)
        and not x.startswith("the and of ") and not _known(x)
    ]
    assert not missing, _report(missing)


def test_agents_errors_and_names_are_translated():
    """De los agentes salen en pantalla sus nombres, lo que hacen y por qué se pararon."""
    found = [x for oil in (False, True) for r in agents.team(oil) for x in (r.name, r.duty)]
    for name in ("agents.py", "assistant.py", "brief.py", "gather.py", "notes.py"):
        for node in ast.walk(ast.parse((HERE / name).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Raise):
                found += messages(ast.unparse(node))
    missing = [x for x in found if not _known(x)]
    assert not missing, _report(missing)


def test_every_script_text_is_translated():
    used = {
        x for path in (HERE / "static").glob("*.js") if path.name != "idioma.js"
        for x in re.findall(r'\bT\("((?:[^"\\]|\\.)*)"', path.read_text(encoding="utf-8"))
    }
    known = i18n.catalog("en")
    missing = sorted(x for x in used if x not in known.script and x not in known.terms)
    assert not missing, _report([f"navegador: {x}" for x in missing])


def test_translations_keep_every_variable():
    for name, section in _sections().items():
        for source, target in section.items():
            assert sorted(HOLES.findall(source)) == sorted(HOLES.findall(target)), (name, source)
    # Un mensaje casi sin texto propio encajaría en frases ajenas.
    for source in i18n.catalog("en").data["mensajes"]:
        assert len(re.sub(r"\{\d\}|\W", "", source)) >= 6 or "{" not in source, source


def test_places_and_metals_have_a_name_in_english():
    terms = i18n.catalog("en").terms
    names = {p.country for c in companies.catalog().values() for p in c.projects}
    names |= set(re.findall(r'data-pais="([^"]+)"', (HERE / "static/mapa.svg").read_text()))
    names |= {*companies.METALS, *companies.FUELS}
    assert not names - set(terms)
    # Un nombre propio no se traduce, pero «Cuenca Pérmica» o «A y B» sí.
    described = re.compile(
        r"\b(y|centro|complejo|crudo|cuenca|golfo|licencias|mar|oeste|sudeste|operaciones|proyectos"
        r"|regalías|región|cielo abierto|subterránea|refinería)\b", re.I)
    projects = {p.name for c in companies.catalog().values() for p in c.projects}
    assert not {x for x in projects if described.search(x)} - set(terms)


def test_short_names_are_translated():
    """Una palabra suelta no parece una frase, así que estas se miran una a una."""
    names = set(web.STEP_NAMES.values()) | {*web.METALS, *web.STAGES}
    names |= {title for title, _ in connections.GROUPS.values()} | {t[1] for t in tabs.TABS}
    names |= {connections.another("2").title, connections.MARKS["ia"]}
    for service in [*connections.SERVICES.values(), connections.another("2")]:
        names.add(service.tag)
        for field in service.fields:
            names |= {field.label, *(text for _, text in field.options)}
    names |= {x for f in funds.FUNDS.values() for x in (f.name, f.group, f.note) if x}
    missing = sorted(x for x in names if not _known(x) and x not in ai.PROVIDERS.values())
    assert not missing, _report(missing)
