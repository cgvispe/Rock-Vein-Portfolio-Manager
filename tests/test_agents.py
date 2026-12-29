"""El equipo de agentes con un proveedor simulado: ninguna prueba sale a Internet."""

import json
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from cartera import agents, ai, valuation, web
from cartera.models import Analysis, AnalysisSource, User

from .test_valuation import SIMPLE
from .test_web import _login, client  # noqa: F401

KEY = "clave-secreta"
DOCUMENT = "Las reservas son de 120 millones de toneladas.\nLa inversión inicial es de 1.500 USD."
FORM = {
    "compania": "Minera Ficticia", "precio": "5", "divisa": "CAD", "titulo1": "Estudio",
    "fecha1": "2026-01-02", "url1": "https://example.com/estudio", "texto1": DOCUMENT,
}


def _figure(value, quote, source=1):
    return {"nombre": "Dato", "valor": value, "unidad": "", "fecha": "2026", "fuente": source,
            "cita": quote}


REPORT = {
    "conclusion": "Es una mina normal.", "confianza": "media", "faltan": [],
    "cambiaria_de_opinion": [], "afirmaciones": [
        {"tipo": "hecho", "texto": "Con respaldo.", "cifras": ["C1"],
         "efecto": "a favor"},
        {"tipo": "hecho", "texto": "Sin respaldo.", "cifras": ["C9"],
         "efecto": "en contra"},
        {"tipo": "opinión", "texto": "<script>alert(1)</script>", "cifras": [],
         "efecto": "neutro"},
    ],
}
NOWHERE = {"detalle": "", "cifras": []}
GEOLOGY = {**REPORT, "yacimiento": {
    "nombre": "Pórfido de cobre", "modelo": "porfido_cu", "detalle": "Lo dicen sus rocas.",
    "encaja": [{"detalle": "Es grande.", "cifras": ["C1", "C9"]}], "no_encaja": [],
    "por_demostrar": [], "sondeo_clave": NOWHERE,
}, "produccion": {"estado": "con estudio", "detalle": "Tiene un estudio.", "cifras": ["C1"]},
    "corte": {"metal": "ninguno", "costes": [], "recuperacion": 0, "regalia": 0, "cifras": []}}
SCENARIO = {
    k: [float(n) for n in v.split(";")] if k in ("production", "cost", "sustaining") else float(v)
    for k, v in SIMPLE.items() if k not in ("share_price", "fx")
} | {"build": 1, "depreciation": 3, "other": 0.0, "exercise": 0.0, "working": 0.0}
NOTHING = {"valor": 0.0, "motivo": "", "cifras": []}
CONTRASTS = {
    "publicado": {**NOTHING, "impuestos": "después", "descuento": 0.0, "precio": 0.0},
    "aparte": [], "multiplo": NOTHING,
}
ANSWERS = {
    "datos": {"cifras": [
        _figure("120", "reservas son de 120 millones"), _figure("999", "reservas son de 999"),
    ], "faltan": ["Permisos"]},
    "geologia": GEOLOGY, "finanzas": REPORT, "riesgos": REPORT,
    "valoracion": {"prudente": SCENARIO, "base": SCENARIO, "favorable": SCENARIO, "motivos": [],
                   "faltan": [], "metal": "cobre", **CONTRASTS},
    "contrario": {"veredicto": "no resiste", "razon": "Es cara.", "golpes": [], "a_favor": [],
                  "comprobaciones": []},
    "auditor": {"veredicto": "aprobado", "resumen": "Todo cuadra.", "problemas": []},
}


@pytest.fixture
def connected(monkeypatch):
    for name, value in {
        "AI_PROVIDER": "openai", "AI_URL": "https://ia.example", "AI_MODEL": "modelo-1",
        "AI_KEY": KEY, "AI_USER_EMAIL": "ana@example.com", "AI_PRICE_INPUT": "1",
        "AI_PRICE_OUTPUT": "5",
    }.items():
        monkeypatch.setenv(name, value)


def _point(title, detail="Lo dice el informe.", figures=("C1",)):
    return {"titulo": title, "detalle": detail, "tipo": "hecho", "cifras": list(figures)}


def _question(answer, bars=()):
    return {
        "respuesta": answer, "tono": "bien", "detalle": "Según las cuentas publicadas.",
        "tipo": "hecho", "cifras": ["C1"], "barras": list(bars),
    }


FRONT = {
    "conclusion": "La mina es buena, pero todavía no está construida.",
    "que_hace": "Quiere construir una mina de cobre.",
    "que_hacer": "Hay que esperar al estudio definitivo.",
    "alcance": "Cuenta la mina y la caja.",
    "dinero": _question("Todavía no"), "pagos": _question("Sí, con su caja"),
    "duracion": _question("Diez años"),
    "a_favor": [_point("Reservas medidas"), _point("Sin deudas")],
    "en_contra": [_point("Obra sin empezar"), _point("Un solo proyecto")],
    "faltan": [_point("El estudio definitivo")],
    "proyectos": [{
        "nombre": "Mina Uno", "lugar": "Chile", "metales": ["Cobre"], "situacion": "En estudio",
        "documentos": "Tiene reservas publicadas.", "en_valor": "sí", "cifras": ["C1"],
    }],
    "hitos": [{"fecha": "2028", "hito": "Decisión de construir.", "cifras": []}],
    "riesgos": [{
        "riesgo": "Baja el cobre", "probabilidad": "media", "impacto": "alto",
        "senal": "Tres meses seguidos de bajada",
    }],
}
BRIEF = json.dumps(FRONT)
UNKNOWN = {
    "fase": {"estado": "no consta", "detalle": "", "cifras": []}, "pasos": [], "accionistas": [],
    "defensas": [], "estudios": [], "directivos": [], "criterios": [],
}


class Provider:
    """Contesta por orden lo que diría cada agente y apunta lo que se le envía."""

    def __init__(self, answers=None):
        self.answers = list(answers or [json.dumps(ANSWERS[r.key]) for r in agents.ROLES])
        self.sent, self.briefs, self.companies = [], [], []
        self.brief, self.company = BRIEF, json.dumps(UNKNOWN)

    def __call__(self, url, headers, json, timeout):
        call = {"url": url, "headers": headers, "body": json}
        if "que_hace" in str(json):  # la portada: el último encargo, aparte de los siete
            self.briefs.append(call)
            answer = self.brief
        elif agents.COMPANY.order[:60] in str(json):  # también aparte: solo en mineras
            self.companies.append(call)
            answer = self.company
        else:
            self.sent.append(call)
            answer = self.answers.pop(0)
        if isinstance(answer, httpx.Response):
            return answer
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, json={
            "status": "completed", "usage": {"input_tokens": 1000, "output_tokens": 200},
            "output": [{"type": "message", "content": [{"type": "output_text", "text": answer}]}],
        })


@pytest.fixture
def provider(monkeypatch):
    fake = Provider()
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: fake(*a, **k))
    monkeypatch.setattr(ai, "_pause", lambda seconds: None)
    return fake


@pytest.fixture
def wait(monkeypatch):
    """Espera a que termine el hilo antes de seguir."""
    start = agents.start

    def and_wait(*args):
        thread = start(*args)
        if thread:
            thread.join(30)
        return thread

    monkeypatch.setattr(web.agents, "start", and_wait)


def _create(client, session, **changes):  # noqa: F811
    _login(client)
    response = client.post("/analisis", data={**FORM, **changes})
    session.expire_all()
    return session.scalars(select(Analysis)).one(), response


# --- Conexión ---


def test_off_unless_configured_for_this_user(monkeypatch, connected):
    ana, other = User(email="ana@example.com"), User(email="b@example.com")
    assert ai.settings_for(ana).host == "ia.example"
    assert ai.settings_for(other) is None
    assert KEY not in repr(ai.settings_for(ana))
    monkeypatch.delenv("AI_PROVIDER")
    assert ai.settings_for(ana) is None


@pytest.mark.parametrize("name, value", [
    ("AI_PROVIDER", "otro"), ("AI_URL", "http://ia.example"), ("AI_URL", ""), ("AI_MODEL", ""),
    ("AI_URL", "https://u:p@ia.example"), ("AI_KEY", ""), ("AI_PRICE_INPUT", ""),
    ("AI_MAX_USD", "-1"),
])
def test_bad_configuration_is_refused(monkeypatch, connected, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ai.AIError) as error:
        ai.settings_for(User(email="ana@example.com"))
    assert KEY not in str(error.value)


def test_local_model_needs_no_key_nor_price(monkeypatch, connected):
    monkeypatch.setenv("AI_PROVIDER", "compatible")
    monkeypatch.setenv("AI_URL", "http://host.docker.internal:11434")
    for name in ("AI_KEY", "AI_PRICE_INPUT", "AI_PRICE_OUTPUT"):
        monkeypatch.delenv(name)
    settings = ai.settings_for(User(email="ana@example.com"))
    assert settings.local and settings.worst(10**6) == 0


REPLIES = {
    "anthropic": ("/v1/messages", {
        "stop_reason": "end_turn",
        "content": [{"type": "thinking"}, {"type": "text", "text": "{}"}],
        "usage": {"input_tokens": 100, "cache_creation_input_tokens": 400, "output_tokens": 10},
    }, Decimal("0.00065")),  # (100 + 400 × 1,25) × 1 + 10 × 5, por millón
    "openai": ("/v1/responses", {
        "status": "completed", "usage": {"input_tokens": 100, "output_tokens": 10},
        "output": [{"type": "reasoning"}, {"type": "message", "content": [
            {"type": "output_text", "text": "{}"}]}],
    }, Decimal("0.00015")),
    "gemini": ("/v1beta/models/m:generateContent", {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"text": "pienso", "thought": True}, {"text": "{}"}]}}],
        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 4,
                          "thoughtsTokenCount": 6},
    }, Decimal("0.00015")),
    "compatible": ("/v1/chat/completions", {
        "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10},
    }, Decimal("0.00015")),
}


def _settings(name="openai", limit="5"):
    return ai.Settings(
        name, "https://ia.example", "m", Decimal(1), Decimal(5), Decimal(limit), KEY
    )


@pytest.mark.parametrize("name", REPLIES)
def test_each_provider(provider, name):
    path, data, cost = REPLIES[name]
    provider.answers = [httpx.Response(200, json=data)]
    reply = ai.ask(_settings(name), "fuentes", "encargo", {"type": "object"})
    sent = provider.sent[0]
    assert sent["url"] == "https://ia.example" + path
    assert any(KEY in value for value in sent["headers"].values())
    body = json.dumps(sent["body"])
    assert "fuentes" in body and "encargo" in body and "object" in body
    assert KEY not in body and KEY not in sent["url"]
    assert "tools" not in sent["body"]
    assert reply.text == "{}" and reply.tokens_out == 10
    assert reply.cost == cost


def test_cut_answers_are_not_used(provider):
    path, data, _ = REPLIES["anthropic"]
    provider.answers = [httpx.Response(200, json={**data, "stop_reason": "max_tokens"})]
    reply = ai.ask(_settings("anthropic"), "a", "b", {})
    assert reply.text == "" and reply.cost > 0


@pytest.mark.parametrize("answers, calls, uncertain", [
    ([httpx.Response(401, text=KEY)], 1, False),
    ([httpx.Response(500, text=KEY), httpx.Response(529, text=KEY)], 2, False),
    ([httpx.ConnectError(KEY)], 1, False),
    ([httpx.ReadTimeout(KEY)], 1, True),
    ([httpx.Response(200, text=KEY)], 1, True),
    ([httpx.Response(302, headers={"location": "https://otra.example"})], 1, False),
])
def test_provider_errors_do_not_reveal_anything(provider, answers, calls, uncertain):
    provider.answers = answers
    with pytest.raises(ai.AIError) as error:
        ai.ask(_settings(), "fuentes", "encargo", {})
    assert len(provider.sent) == calls
    assert error.value.uncertain is uncertain
    assert KEY not in str(error.value) and "fuentes" not in str(error.value)


# --- Comprobaciones del código ---


@pytest.mark.parametrize("value, quote, source, good", [
    ("120", "Las  RESERVAS son de 120 millones", 1, True),
    ("1.500", "inversión inicial es de 1.500 USD", 1, True),
    ("120", "reservas son de 120 millones de onzas", 1, False),  # cita inventada
    ("20", "reservas son de 120 millones", 1, False),  # parte de otro número
    ("1", "inversión inicial es de 1.500 USD", 1, False),
    ("mil", "inversión inicial es de 1.500 USD", 1, False),
    ("120", "reservas son de 120 millones", 2, False),
    ("120", "120", 1, False),
])
def test_quotes_are_checked(value, quote, source, good):
    facts = {"cifras": [_figure(value, quote, source)], "faltan": []}
    checked = agents.check_figures(facts, [AnalysisSource(title="", body=DOCUMENT)])
    assert bool(checked["cifras"]) is good and bool(checked["bloqueadas"]) is not good


def test_schemas_are_accepted_by_strict_providers():
    def walk(node):
        if isinstance(node, dict):
            assert "$ref" not in node
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for item in node.values():
                walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for role in (
        *agents.ROLES, agents.DRILLS, agents.COMPANY, agents.EXPLORER, *agents.team(True)
    ):
        walk(agents.schema(role.answer))
    walk(agents.schema(agents.OilRevised))


def test_the_oil_team_asks_for_what_the_program_reads():
    team = agents.team(True)
    assert [r.key for r in team] == [r.key for r in agents.ROLES]
    names = set(agents.OilScenario.model_fields)
    assert names == set(valuation.OIL_LABELS) - {"share_price", "fx"}
    order = next(r.order for r in team if r.key == "valoracion")
    assert all(f"`{name}`" in order for name in names)
    assert not any("mina" in r.order or "metal" in r.order for r in team)


# --- Recorrido completo ---


def test_nothing_is_sent_without_connection(client, session, provider):  # noqa: F811
    _login(client)
    assert "apagada" in client.get("/analisis").text
    assert "apagada" in client.post("/analisis", data=FORM).text
    assert session.scalars(select(Analysis)).all() == [] and provider.sent == []
    assert "Cobre Valdeluna" in client.get("/analisis/ejemplo").text


def test_complete_analysis(client, session, provider, connected, wait):  # noqa: F811
    analysis, page = _create(client, session)
    assert provider.sent == []  # guardar no envía
    assert "ia.example" in page.text and "Enviar y analizar" in page.text
    page = client.post(f"/analisis/{analysis.id}/enviar")
    session.expire_all()
    assert analysis.status == agents.DONE and analysis.error is None
    assert analysis.tokens_in == 9000 and analysis.cost == Decimal("0.018")
    assert [f["valor"] for f in analysis.steps["datos"]["bloqueadas"]] == ["999"]
    # El cambio es 1,6 / 1,25 = 1,28 CAD por USD, y el valor, 80 millones entre 10 de acciones.
    assert analysis.steps["resultado"]["base"]["valor_por_accion"] == "10.24"
    assert page.text.count("Sin cifra que lo respalde") == 3
    assert "<script>alert" not in page.text and "&lt;script&gt;" in page.text
    # Cambiar un supuesto recalcula sin preguntar a nadie.
    calls = len(provider.sent)
    changed = client.get(f"/analisis/{analysis.id}?cash=30")
    assert "11,52 CAD" in changed.text and len(provider.sent) == calls
    assert "Caja menos deuda, hoy: " in client.get(f"/analisis/{analysis.id}?cash=x").text
    client.post(f"/analisis/{analysis.id}/enviar")
    assert len(provider.sent) == calls  # terminado: no se repite
    client.post(f"/analisis/{analysis.id}/borrar")
    assert session.scalars(select(AnalysisSource)).all() == []


def test_only_public_material_is_sent(client, session, provider, connected, wait):  # noqa: F811
    from .conftest import FLEX
    _login(client)
    client.post("/importar/flex", files={"archivo": ("i.xml", FLEX)})
    analysis, _ = _create(client, session)
    client.post(f"/analisis/{analysis.id}/enviar")
    assert len(provider.sent) == 7
    for call in provider.sent:
        body = json.dumps(call["body"], ensure_ascii=False)
        assert "Minera Ficticia" in body and "120 millones" in body
        for private in ("ana@example.com", "ORO.F", "U0000", KEY):
            assert private not in body
    # Lo que no pasó la comprobación tampoco llega a los demás agentes.
    assert "999" not in provider.sent[1]["body"]["input"]


def test_failure_keeps_finished_work(client, session, provider, connected, wait):  # noqa: F811
    answers = provider.answers
    provider.answers = [answers[0], httpx.Response(401, text=KEY)]
    analysis, _ = _create(client, session)
    page = client.post(f"/analisis/{analysis.id}/enviar")
    assert "rechazó la clave" in page.text and "Continuar" in page.text and KEY not in page.text
    provider.answers = answers[1:]
    client.post(f"/analisis/{analysis.id}/enviar")
    session.expire_all()
    assert analysis.status == agents.DONE and len(provider.sent) == 8


def test_bad_format_is_retried_once(client, session, provider, connected, wait):  # noqa: F811
    provider.answers = ["no es JSON", '{"cifras": []}']
    analysis, _ = _create(client, session)
    page = client.post(f"/analisis/{analysis.id}/enviar")
    assert "no entregó una respuesta válida" in page.text and len(provider.sent) == 2


def _priced(**changes):
    return json.dumps({
        **ANSWERS["valoracion"], **dict.fromkeys(agents.SCENARIOS, {**SCENARIO, **changes})})


def test_bad_assumptions_go_back_to_their_author(
    client, session, provider, connected, wait,  # noqa: F811
):
    analysis, _ = _create(client, session)
    provider.answers[4:5] = [_priced(cost=[1.0, 2.0]), _priced()]
    client.post(f"/analisis/{analysis.id}/enviar")
    session.expire_all()
    assert analysis.status == agents.DONE and len(provider.sent) == 8
    assert "uno por año de producción" in provider.sent[5]["body"]["input"]


def test_without_a_valuation_nobody_else_works(
    client, session, provider, connected, wait,  # noqa: F811
):
    analysis, _ = _create(client, session)
    provider.answers[4:5] = [_priced(cost=[1.0, 2.0])] * 3
    page = client.post(f"/analisis/{analysis.id}/enviar").text
    session.expire_all()
    assert analysis.status == agents.FAILED and len(provider.sent) == 7
    assert "No se pudo calcular la valoración" in page and "contrario" not in analysis.steps


def test_scenarios_must_be_in_order(client, session, connected):  # noqa: F811
    analysis, _ = _create(client, session)
    answer = {**ANSWERS["valoracion"], "prudente": {**SCENARIO, "price": 99.0}}
    assert "de menor a mayor" in agents.check_scenarios(analysis, answer)


def test_a_producing_mine_is_valued(client, session, provider, connected, wait):  # noqa: F811
    analysis, _ = _create(client, session)
    provider.answers[4] = _priced(build=0, capex=0.0, debt=0.0, cash=-20.0, other=30.0)
    page = client.post(f"/analisis/{analysis.id}/enviar").text
    session.expire_all()
    base = analysis.steps["resultado"]["base"]
    # 180 de la mina − 15 de gastos − 20 de deuda + 30 de otros, entre 10 acciones y a 1,28.
    assert base["valor_por_accion"] == "22.40" and "ampliacion_necesaria_millones_usd" not in base
    assert "Con la mina en marcha" in page and "Coste previsto" in page
    assert "Tras ampliar capital" not in page


def test_everyone_uses_the_same_quote(client, session, provider, connected, wait):  # noqa: F811
    analysis, _ = _create(client, session)
    client.post(f"/analisis/{analysis.id}/enviar")
    assert "CAD_por_1_USD" not in provider.sent[0]["body"]["input"]
    for call in provider.sent[1:]:
        assert '"CAD_por_1_USD": "1.2800"' in call["body"]["input"]


def test_cached_reading_is_cheaper(provider):
    path, data, _ = REPLIES["anthropic"]
    usage = {"input_tokens": 100, "cache_read_input_tokens": 1000, "output_tokens": 10}
    provider.answers = [httpx.Response(200, json={**data, "usage": usage})]
    reply = ai.ask(_settings("anthropic"), "a", "b", {})
    assert reply.tokens_in == 1100 and reply.cost == Decimal("0.00025")


def test_spending_limit(client, session, provider, connected, wait, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AI_MAX_USD", "0.125")  # una llamada en el peor caso cuesta 0,121
    analysis, page = _create(client, session)
    assert "tu máximo es 0,1" in page.text
    page = client.post(f"/analisis/{analysis.id}/enviar")
    assert "gasto máximo" in page.text and 0 < len(provider.sent) < 7
    session.expire_all()
    assert analysis.cost <= Decimal("0.125")


def test_uncertain_failures_count_as_spent(client, session, provider, connected, wait):  # noqa: F811
    provider.answers = [httpx.ReadTimeout("x")]
    analysis, _ = _create(client, session)
    client.post(f"/analisis/{analysis.id}/enviar")
    session.expire_all()
    assert analysis.status == agents.FAILED and analysis.cost > Decimal("0.12")


def test_interrupted_analysis_can_continue(client, session, provider, connected):  # noqa: F811
    analysis, _ = _create(client, session)
    analysis.status = agents.RUNNING
    session.commit()
    assert "se cerró a medias" in client.get(f"/analisis/{analysis.id}").text


def test_one_at_a_time(client, session, provider, connected):  # noqa: F811
    analysis, _ = _create(client, session)
    lock = agents.refresh.acquire(agents.LOCK)
    try:
        assert "Ya hay un análisis" in client.post(f"/analisis/{analysis.id}/enviar").text
    finally:
        agents.refresh.release(lock, agents.LOCK)
    assert provider.sent == []


@pytest.mark.parametrize("changes", [
    {"compania": ""}, {"precio": "x"}, {"precio": "0"}, {"divisa": "EUR"}, {"divisa": "AUD"},
    {"texto1": " "}, {"fecha1": "ayer"}, {"texto1": "a" * (agents.MAX_CHARACTERS + 1)},
])
def test_bad_forms_save_nothing(client, session, connected, changes):  # noqa: F811
    _login(client)
    client.post("/analisis", data={**FORM, **changes})
    assert session.scalars(select(Analysis)).all() == []


def test_links_to_sources_are_only_https(client, session, connected):  # noqa: F811
    analysis, _ = _create(client, session, url1="javascript:alert(1)")
    assert agents.sources_of(session, analysis)[0].url == ""


def test_example_matches_the_agents(client):  # noqa: F811
    """El ejemplo tiene la forma que entregan los agentes y sus referencias existen."""
    data = json.loads(web.EXAMPLE.read_text(encoding="utf-8"))
    known = set(agents.evidence(data["steps"]))
    used = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "cifras" and value and isinstance(value[0], str):
                    used.update(value)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data["steps"])
    assert used <= known
    assert all(1 <= c["fuente"] <= len(data["sources"]) for c in data["steps"]["datos"]["cifras"])
    assert not any(c["sin_respaldo"] for r in ("geologia", "finanzas", "riesgos")
                   for c in data["steps"][r]["afirmaciones"])
    _login(client)
    for scenario in agents.SCENARIOS:
        assert client.get(f"/analisis/ejemplo?escenario={scenario}").status_code == 200
