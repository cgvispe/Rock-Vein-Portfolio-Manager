"""Los capítulos de un análisis, su semáforo y lo que escribe la persona en ellos."""

import json
import re
from copy import deepcopy
from decimal import Decimal

import pytest
from sqlalchemy import select

from cartera import agents, chapters, remarks, studies
from cartera.models import Analysis, StudyNote, User

from .test_agents import GEOLOGY, connected, provider, wait  # noqa: F401
from .test_studies import NEW, _answers, _done, _latest, _news, _revised
from .test_web import client  # noqa: F401

MINE = "Esperaría al permiso. <b>Ojo</b>"
END = {"texto": MINE, "cambio": "Otro retraso", "postura": "espera", "valor": "7,40"}


@pytest.fixture
def done(client, session, provider, connected, wait):  # noqa: F811
    return _done(client, session, provider)


def _write(client, a, part="conclusion", **form):  # noqa: F811
    return client.post(f"/analisis/{a.id}/notas/{part}", data=form)


def _notes(session, a):
    session.expire_all()
    return {n.part: n for n in session.scalars(
        select(StudyNote).where(StudyNote.analysis_id == a.id))}


def _section(page, name):
    return page[page.index(f'id="{name}"'):].split("</section>")[0]


def test_one_chapter_at_a_time(client, done):  # noqa: F811
    for part in remarks.PARTS:
        page = client.get(f"/analisis/{done.id}?parte={part}").text
        shown = [x for x in re.findall(r'<section class="a-part" id="parte-([\w-]+)"[^>]*>', page)
                 if f'id="parte-{x}" hidden' not in page
                 and not re.search(rf'id="parte-{x}"[^>]* hidden', page)]
        assert shown == [part]
        assert f'data-parte="{part}" aria-current="page"' in page
    assert client.get(f"/analisis/{done.id}?parte=nada").status_code == 200
    # Las cuentas con otros supuestos abren su capítulo.
    page = client.get(f"/analisis/{done.id}?escenario=prudente").text
    assert 'data-parte="valoracion" aria-current="page"' in page


def test_write_change_and_delete(client, session, done):  # noqa: F811
    page = _write(client, done, **END).text
    assert "Nota guardada." in page and "&lt;b&gt;Ojo" in page and "<b>Ojo" not in page
    kept = _notes(session, done)["conclusion"]
    assert (kept.value, kept.stance, kept.change) == (Decimal("7.4"), "espera", "Otro retraso")
    assert "En espera" in page and "7,40 CAD" in _section(page, "tu-conclusion")
    page = _write(client, done, "geologia", texto="Pocos sondeos\r\nprofundos").text
    assert "Pocos sondeos\nprofundos" in _section(page, "nota-geologia")
    assert 'data-parte="geologia" aria-current="page"' in page and "Con nota tuya" in page
    together = _section(client.get(f"/analisis/{done.id}?parte=notas").text, "parte-notas")
    assert "Pocos sondeos" in together and "Ojo" in together
    _write(client, done, "geologia", texto="Otra cosa")
    assert _notes(session, done)["geologia"].body == "Otra cosa"
    assert "Nota borrada." in _write(client, done, "geologia", texto="  ").text
    assert set(_notes(session, done)) == {"conclusion"}
    client.post(f"/analisis/{done.id}/borrar")
    assert session.scalars(select(StudyNote)).all() == []


def test_a_mistake_does_not_lose_what_was_typed(client, session, done):  # noqa: F811
    for wrong in ("mucho", "-3", "9" * 20):
        page = _write(client, done, **{**END, "valor": wrong})
        assert page.status_code == 200 and "Otro retraso</textarea>" in page.text, wrong
        assert 'role="alert"' in page.text and f'value="{wrong}"' in page.text
        # Los enlaces siguen llevando al análisis, aunque la dirección sea otra.
        assert 'href="?parte' not in page.text
    page = _write(client, done, "geologia", texto="x" * (remarks.LONGEST + 1)).text
    assert "demasiado larga" in page and not _notes(session, done)


def test_only_where_it_makes_sense(client, session, done):  # noqa: F811
    assert _write(client, done, "resumen", texto="x").status_code == 404
    assert _write(client, done, "otra", texto="x").status_code == 404
    done.status = agents.FAILED
    session.commit()
    assert _write(client, done, **END).status_code == 404
    page = client.get(f"/analisis/{done.id}").text
    assert "Escribir tu conclusión" not in page
    example = client.get("/analisis/ejemplo").text
    assert "Tu conclusión" not in example and "Cómo se decide" in example


def test_notes_follow_the_updates_but_not_a_second_opinion(client, session, done):  # noqa: F811
    _write(client, done, **END)
    when = _notes(session, done)["conclusion"].written_at
    client.post(f"/analisis/{done.id}/actualizar", data=NEW)
    after = _latest(session)
    assert after.id != done.id
    copy = _notes(session, after)["conclusion"]
    assert (copy.body, copy.value, copy.written_at) == (MINE, Decimal("7.4"), when)
    for made in (studies.redo(session, done, None), studies.repeat(session, done, "valoracion")):
        assert _notes(session, made)["conclusion"].body == MINE
    assert not _notes(session, studies.second_opinion(session, done, ""))
    # Cada copia va por su lado.
    after.status = agents.DONE
    session.commit()
    _write(client, after, texto="Ahora sí")
    assert _notes(session, done)["conclusion"].body == MINE


def test_notes_are_never_sent(client, session, provider, done):  # noqa: F811
    _write(client, done, **END)
    provider.sent.clear()
    provider.briefs.clear()
    provider.answers = _answers(_news(), GEOLOGY, valuation=_revised([]))
    client.post(f"/analisis/{done.id}/actualizar", data=NEW)
    client.post(f"/analisis/{_latest(session).id}/enviar")
    client.post(f"/analisis/{done.id}/portada")
    here = {"pregunta": "¿Qué dice?", "pantalla": f"/analisis/{done.id}", "incluir": True}
    provider.brief = json.dumps({"respuesta": "Vale.", "pantallas": []})
    assert client.post("/ayuda", json=here | {"ia": "1"}).json()["respuesta"] == "Vale."
    # Los agentes de la actualización y tres encargos: dos portadas y la pregunta.
    assert len(provider.sent) > 3 and len(provider.briefs) == 3
    everything = str([provider.sent, provider.briefs, provider.companies])
    assert "Esperaría al permiso" not in everything and "Otro retraso" not in everything


def test_paper_has_the_lights_and_the_notes_only_if_asked(client, session, done):  # noqa: F811
    here = f"/analisis/{done.id}/informe?tipo=completo"
    _write(client, done, **END)
    assert "Incluir mis notas" in client.get(f"/analisis/{done.id}").text
    paper = client.get(here).text
    assert "a-flat" in paper and "Sin nota de la dirección" in paper
    assert "Ojo" not in paper and "Notas del lector" not in paper
    paper = client.get(f"{here}&notas=1").text
    assert "Notas del lector" in paper and "&lt;b&gt;Ojo" in paper and "7,4 CAD" in paper
    assert "Notas del lector" not in client.get(
        "/analisis/ejemplo/informe?tipo=completo&notas=1").text


def test_paper_in_the_other_language_keeps_the_note_as_written(client, session, done):  # noqa: F811
    _write(client, done, **{**END, "texto": "Resumen"})
    done.language = "en"  # el análisis está en inglés y las pantallas, en español
    session.commit()
    paper = client.get(f"/analisis/{done.id}/informe?tipo=completo&notas=1").text
    assert "Reader’s notes" in paper and "On hold" in paper and "7.4 CAD" in paper
    assert '<p class="original">Resumen</p>' in paper and "Notas del lector" not in paper


def _claims(*effects, confidence="media", loose=0):
    found = [{"efecto": x} for x in effects]
    return {"confianza": confidence, "afirmaciones": [
        *found, *({"efecto": "a favor", "sin_respaldo": True} for _ in range(loose))]}


@pytest.mark.parametrize(("answer", "tone"), [
    (_claims("a favor", "a favor", "en contra"), chapters.GOOD),
    (_claims("a favor", "a favor", "en contra", confidence="baja"), chapters.CARE),
    (_claims("a favor", "en contra"), chapters.CARE),
    (_claims("en contra"), chapters.CARE),
    (_claims("en contra", "en contra"), chapters.BAD),
    (_claims("en contra", "en contra", loose=4), chapters.BAD),
    (_claims("neutro"), chapters.NONE),
])
def test_light_of_a_specialist(answer, tone):
    assert chapters.balance(answer)[0] == tone


def test_lights_of_the_other_chapters():
    front = {"pagos": {"tono": "bien", "respuesta": "Sí"},
             "dinero": {"tono": "atención", "respuesta": "Aún no"}, "riesgos": []}
    a = Analysis(steps={
        "contrario": {"veredicto": "resiste con condiciones"},
        "auditor": {"veredicto": "rechazado"}, "finanzas": _claims("a favor"),
    }, share_price=Decimal(1), currency="CAD", status=agents.DONE)
    found = chapters.build(a, front)
    assert list(found) == list(remarks.PARTS)
    assert {k: c.tone for k, c in found.items()} == {
        "resumen": chapters.CARE, "valoracion": chapters.NONE, "compania": chapters.NONE,
        "geologia": chapters.NONE, "finanzas": chapters.CARE, "comprobaciones": chapters.BAD,
    }
    assert found["finanzas"].text == "Aún no"
    assert chapters.build(a, None)["finanzas"].tone == chapters.GOOD
    better = deepcopy(front)
    better["dinero"]["tono"] = "bien"
    assert chapters.build(a, better)["finanzas"].tone == chapters.GOOD
    better["riesgos"] = [{"probabilidad": "alta", "impacto": "alto"}]
    assert chapters.build(a, better)["finanzas"].tone == chapters.CARE


def test_notes_belong_to_who_writes_them(session, done):
    owner = session.get(User, done.user_id)
    other = User(email="otra@example.com", password_hash="x")
    session.add(other)
    session.commit()
    remarks.write(session, owner, done, "geologia", {"texto": "Mía"})
    assert remarks.of(session, other, done) == {}
