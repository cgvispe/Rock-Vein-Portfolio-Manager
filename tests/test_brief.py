"""La portada del informe, su traducción y su versión para PDF."""

import json
from decimal import Decimal

import httpx
import pytest
from markupsafe import escape

from cartera import agents, brief, report, web
from cartera.models import User

from .test_agents import (  # noqa: F401
    BRIEF,
    FRONT,
    _create,
    _point,
    _priced,
    _question,
    connected,
    provider,
    wait,
)
from .test_web import _login, client  # noqa: F401


@pytest.fixture
def done(client, session, provider, connected, wait):  # noqa: F811
    a, _ = _create(client, session)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE
    return a


def _translation(a, change=lambda text: text):
    """Una «traducción» que solo pone una marca delante, para poder reconocerla."""
    texts = [node[key] for node, key in brief._texts(brief._to_translate(a))]
    return json.dumps({"textos": [
        {"id": i, "texto": f"EN {change(t)}"} for i, t in enumerate(texts)
    ]})


def test_front_page_comes_first(client, provider, done):  # noqa: F811
    assert len(provider.briefs) == 1
    sent = json.dumps(provider.briefs[0]["body"], ensure_ascii=False)
    assert "Escribe en español" in sent and "ana@example.com" not in sent
    page = client.get(f"/analisis/{done.id}").text
    assert FRONT["conclusion"] in page and "Exportar en PDF" in page
    # El debate entre agentes no encabeza el informe: va plegado.
    assert page.index("Reservas medidas") < page.index("Cómo se ha revisado")
    assert page.index("Cómo se ha revisado") < page.index("El contrario")


def test_figures_out_of_nowhere_are_marked(client, session, provider, done):  # noqa: F811
    provider.brief = json.dumps({
        **FRONT,
        "a_favor": [
            _point("Reservas de 120 millones"), _point("Vale 777 millones", figures=["C9"]),
        ],
        "dinero": _question("Sí", [
            {"nombre": "Una", "valor": 120, "unidad": "Mt", "cifra": "C1"},
            {"nombre": "Otra", "valor": 555, "unidad": "Mt", "cifra": "C1"},
        ]),
    })
    client.post(f"/analisis/{done.id}/portada")
    session.expire_all()
    good, bad = done.steps["portada"]["a_favor"]
    assert good["dudas"] == [] and not good["sin_respaldo"]
    assert bad["dudas"] == ["777"] and bad["cifras"] == [] and bad["sin_respaldo"]
    assert done.steps["portada"]["dinero"]["barras"] == []  # 555 no es lo que dice C1
    assert "777" in client.get(f"/analisis/{done.id}").text


@pytest.mark.parametrize("answer", ["no es JSON", httpx.Response(401, text="x")])
def test_analysis_survives_without_front_page(
    client, session, provider, connected, wait, answer,  # noqa: F811
):
    provider.brief = answer
    a, _ = _create(client, session)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE and "portada" not in a.steps
    page = client.get(f"/analisis/{a.id}").text
    assert "Falta la portada" in page and "Escribir la portada, unos" in page
    assert "no está preparado" in client.get(f"/analisis/{a.id}/informe").text
    assert "No se pudo escribir al terminar" in page and a.error
    provider.brief = BRIEF
    client.post(f"/analisis/{a.id}/portada")
    session.expire_all()
    assert "portada" in a.steps and a.error is None
    assert len(provider.sent) == 7  # recuperarla no repite ningún agente


def test_a_spending_limit_is_explained(client, session, provider, connected, wait):  # noqa: F811
    provider.brief = httpx.Response(400, json={"type": "error", "error": {
        "type": "invalid_request_error",
        "message": "You have reached your specified API usage limits."}})
    a, _ = _create(client, session)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert "límite de gasto, aunque quede saldo" in client.get(
        f"/analisis/{a.id}").text and len(provider.briefs) == 1


def test_front_page_respects_the_spending_limit(
    client, session, provider, connected, wait, monkeypatch,  # noqa: F811
):
    a, _ = _create(client, session)
    real = brief._ask

    def nearly_spent(session, a, *rest):
        a.cost = Decimal(1000)
        return real(session, a, *rest)

    monkeypatch.setattr(brief, "_ask", nearly_spent)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.status == agents.DONE and provider.briefs == []


def test_without_value_nothing_is_said_about_the_price(client, session, done):  # noqa: F811
    broken = json.loads(_priced(cost=[1.0, 2.0]))
    done.steps = {**done.steps, "valoracion": broken}
    session.commit()
    built = report.build(done)
    assert built.worth is None and built.curve is None and built.outdated
    page = client.get(f"/analisis/{done.id}/informe").text
    assert report.TEXTS["es"]["no_value"] in page and "r-curve" not in page


def test_translation_is_paid_once(client, session, provider, done):  # noqa: F811
    here = f"/analisis/{done.id}"
    assert "English: traducir, unos" in client.get(here).text
    provider.answers, provider.sent[:] = [_translation(done)], []
    page = client.post(f"{here}/traducir").text
    assert f"EN {FRONT['conclusion']}" in page and report.TEXTS["en"]["barata"] in page
    assert "ana@example.com" not in str(provider.sent)
    client.post(f"{here}/traducir")
    assert len(provider.sent) == 1 and 'name="idioma" value="en"' in client.get(here).text
    # Una portada nueva necesita una traducción nueva.
    client.post(f"{here}/portada")
    session.expire_all()
    assert "traduccion" not in done.steps


def test_translation_cannot_change_a_figure(client, session, provider, done):  # noqa: F811
    wrong = _translation(done, lambda t: t.replace("2028", "2029"))
    provider.answers = [wrong, wrong]
    client.post(f"/analisis/{done.id}/traducir")
    session.expire_all()
    front = done.steps["traduccion"]["portada"]
    assert front["sin_traducir"] == 1 and front["hitos"][0]["fecha"] == "2028"


@pytest.mark.parametrize("before, after, good", [
    ("Son 1.234,5 millones", "It is 1,234.5 million", True),
    ("Son 1.234,5 millones", "It is 1.234,5 million", False),
    ("Pierde -3,2", "It loses 3.2", False),
    ("Son 2.000 millones", "It is 2 billion", False),
    ("Hola", " ", False),
])
def test_faithful(before, after, good):
    assert brief.faithful(before, after, "es", "en") is good


def test_example_can_be_exported_for_free(client, connected, provider):  # noqa: F811
    _login(client)
    spanish = client.get("/analisis/ejemplo/informe?idioma=es").text
    english = client.get("/analisis/ejemplo/informe?idioma=en").text
    assert '<html lang="es"' in spanish and '<html lang="en"' in english
    assert "2,43" in spanish and "2.43" in english and "2,43" not in english
    data = json.loads(web.EXAMPLE.read_text(encoding="utf-8"))["steps"]
    pairs = zip(
        brief._texts(data["portada"]), brief._texts(data["traduccion"]["portada"]), strict=True
    )
    assert all(brief.faithful(a[k], b[k], "es", "en") for (a, k), (b, _) in pairs)
    assert provider.sent == provider.briefs == []


def test_curve_follows_the_controls(client):  # noqa: F811
    _login(client)
    url = "/analisis/ejemplo/curva"
    asked = {"metal": 4.3, "impuesto": 35}
    base = client.get(url, params=asked)
    assert base.status_code == 200 and "<svg" in base.text and "<html" not in base.text
    assert client.get(url, params={**asked, "coste": 40}).text != base.text
    for extreme in ({"metal": 0.01, "coste": 300}, {"metal": 1e6, "impuesto": 99, "ancho": 300}):
        assert client.get(url, params={**asked, **extreme}).status_code == 200
    for bad in ({"metal": 0}, {"metal": "nan"}, {"impuesto": 100}, {"ancho": 9}, {"coste": "inf"}):
        assert client.get(url, params={**asked, **bad}).status_code == 422
    assert client.get("/analisis/otro/curva", params=asked).status_code == 404


def test_language_setting(client, session, provider, connected, wait):  # noqa: F811
    _login(client)
    assert "Elige un idioma" in client.post("/ajustes", data={"idioma": "xx"}).text
    chosen = {"idioma": "es", "analisis": "en"}
    assert "Ajustes guardados" in client.post("/ajustes", data=chosen).text
    session.expire_all()
    assert session.query(User).one().language == "en"
    a, _ = _create(client, session)
    client.post(f"/analisis/{a.id}/enviar")
    session.expire_all()
    assert a.language == "en"
    assert all("inglés" in str(c["body"]) for c in provider.sent + provider.briefs)
    page = client.get(f"/analisis/{a.id}/informe").text
    assert report.TEXTS["en"]["barata"] in page


# --- Resumen o completo ---------------------------------------------------------------------------


def _answer(texts, change=lambda text: f"EN {text}"):
    return json.dumps({"textos": [{"id": i, "texto": change(x)} for i, x in enumerate(texts)]})


def _paper(client, a, kind="completo", language="es"):  # noqa: F811
    return client.get(f"/analisis/{a.id}/informe?tipo={kind}&idioma={language}").text


def test_the_reader_chooses_summary_or_everything(client, done):  # noqa: F811
    page = client.get(f"/analisis/{done.id}").text
    export = page[page.index('id="exportar"'):]
    assert export.count('/informe"') == 2 and 'name="tipo" value="completo"' in export
    whole, short = _paper(client, done), _paper(client, done, "resumen")
    for part in ("Los supuestos y las cuentas", "Las cuentas y la deuda", "Los riesgos",
                 "Cómo se ha revisado", "Cifras y fuentes"):
        assert part in page and part in whole and part not in short
    # Todo lo que enseña la pantalla de cada agente está en el papel.
    texts = {str(escape(node[key])) for node, key in brief._whole(done.steps)}
    seen = {x for x in texts if x in page}
    assert len(seen) > 30 and not {x for x in seen if x not in whole}
    assert FRONT["conclusion"] in whole and "<form" not in whole


def test_everything_can_be_exported_without_the_front_page(client, session, provider, done):  # noqa: F811
    done.steps = {k: v for k, v in done.steps.items() if k != "portada"}
    session.commit()
    provider.sent.clear()
    page = client.get(f"/analisis/{done.id}").text
    assert "?parte=exportar" in page and "Falta la portada" in page and 'value="completo"' in page
    whole = _paper(client, done)
    assert '<html lang="es" class="paper whole"' in whole and "Cifras y fuentes" in whole
    assert done.steps["contrario"]["razon"] in whole
    assert "no está preparado" in _paper(client, done, "resumen")
    assert provider.sent == []
    # Y se puede traducir igual.
    provider.answers = [_answer(brief.pending(done))]
    whole = client.post(f"/analisis/{done.id}/traducir", data={"tipo": "completo"}).text
    assert '<html lang="en"' in whole and f"EN {done.steps['contrario']['razon']}" in whole


def test_the_whole_translation_is_paid_once(client, session, provider, done):  # noqa: F811
    here = f"/analisis/{done.id}"
    assert "no está preparado" in _paper(client, done, language="en")
    provider.answers, provider.sent[:] = [_translation(done)], []
    client.post(f"{here}/traducir")
    session.expire_all()
    # Lo que ya se pagó con el resumen no se vuelve a pedir.
    missing = brief.pending(done)
    assert FRONT["conclusion"] not in missing and done.steps["contrario"]["razon"] in missing
    provider.answers = [_answer(missing)]
    whole = client.post(f"{here}/traducir", data={"tipo": "completo"}).text
    assert f"EN {done.steps['contrario']['razon']}" in whole
    assert f"EN {FRONT['conclusion']}" in whole
    assert "Guardar en PDF" in whole and "Figures and sources" in whole
    client.post(f"{here}/traducir", data={"tipo": "completo"})
    assert len(provider.sent) == 2 and "ana@example.com" not in str(provider.sent)
    # Con una portada nueva solo falta la portada.
    provider.brief = json.dumps({**FRONT, "conclusion": "Otra conclusión."})
    client.post(f"{here}/portada")
    session.expire_all()
    assert brief.pending(done) == ["Otra conclusión."]


def test_the_whole_translation_also_covers_the_summary(client, session, provider, done):  # noqa: F811
    provider.answers = [_answer(brief.pending(done))]
    client.post(f"/analisis/{done.id}/traducir", data={"tipo": "completo"})
    session.expire_all()
    provider.sent.clear()
    assert f"EN {FRONT['conclusion']}" in _paper(client, done, "resumen", "en")
    assert provider.sent == []


def test_a_batch_that_was_paid_is_not_lost(
    client, session, provider, done, monkeypatch,  # noqa: F811
):
    monkeypatch.setattr(brief, "BATCH", 200)
    batches = list(brief._batches(brief.pending(done)))
    assert len(batches) > 1 and sum(batches, []) == brief.pending(done)
    provider.answers = [_answer(batches[0]), *[httpx.Response(500)] * 5]
    client.post(f"/analisis/{done.id}/traducir", data={"tipo": "completo"})
    session.expire_all()
    assert not set(batches[0]) & set(brief.pending(done)) and not brief.ready(done, "en")


def test_the_whole_report_keeps_a_text_whose_figures_changed(
    client, session, provider, done,  # noqa: F811
):
    texts = brief.pending(done)
    bad = next(x for x in texts if brief.values(x, "es"))
    def wrong(x):
        return "EN 987" if x == bad else f"EN {x}"
    provider.answers = [_answer(texts, wrong), json.dumps({"textos": [
        {"id": texts.index(bad), "texto": "EN 987"}]})]
    whole = client.post(f"/analisis/{done.id}/traducir", data={"tipo": "completo"}).text
    assert "EN 987" not in whole and report.TEXTS["en"]["untranslated"] in whole
    session.expire_all()
    assert brief.ready(done, "en") and brief.failed(done) >= 1  # no se vuelve a cobrar


def test_the_whole_example_is_free_in_both_languages(client, connected, provider):  # noqa: F811
    _login(client)
    data = json.loads(web.EXAMPLE.read_text(encoding="utf-8"))["steps"]["traduccion"]
    assert all(brief.faithful(x, y, "es", "en") for x, y in data["frases"].items())
    spanish = client.get("/analisis/ejemplo/informe?tipo=completo&idioma=es").text
    english = client.get("/analisis/ejemplo/informe?tipo=completo&idioma=en").text
    assert '<html lang="es"' in spanish and '<html lang="en"' in english
    assert "107,2 millones" in spanish and "107.2 million" in english
    assert "Ejemplo inventado" in spanish and "Made-up example" in english
    assert "107,2" not in english and "90.000" not in english
    assert provider.sent == provider.briefs == []


def test_figures_copied_from_a_document_stay_as_they_are(done):  # noqa: F811
    figure = done.steps["datos"]["cifras"][0]
    done.steps = {**done.steps, "datos": {**done.steps["datos"], "cifras": [
        {**figure, "valor": "1.234,5", "cita": "Vale 1.234,5 en total"},
        {**figure, "valor": "1.234,5", "cita": ""},
    ]}}
    seen = brief.in_language(done, "en").steps["datos"]["cifras"]
    assert [x["valor"] for x in seen] == ["1.234,5", "1,234.5"]
    assert done.steps["datos"]["cifras"][1]["valor"] == "1.234,5"  # el original no se toca
