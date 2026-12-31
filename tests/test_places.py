"""Dónde está cada proyecto en el mapa y qué indicadores lleva."""

import json
import re
from dataclasses import replace
from datetime import date

from cartera import australia, companies, coordinates, findings, geology, i18n, places
from cartera.models import Analysis, Instrument

from .test_web import _login, client  # noqa: F401


def _profile(key):
    return companies.known(key, companies.Own({}, {}))


def test_every_position_belongs_to_a_project_and_falls_in_its_country():
    known = {f"{c.key}/{p.key}": p for c in companies.catalog().values() for p in c.projects}
    assert len(places._points()) > 600
    for key, (lat, lon, source) in places._points().items():
        assert key in known and source, key
        assert coordinates.inside((lat, lon), known[key].country), key


def test_a_corrected_country_drops_the_position():
    profile = _profile("freeport-mcmoran")
    project = next(p for p in profile.visible if p.key == "morenci")
    assert places.at(profile, project)
    assert places.at(profile, replace(project, stage="Parada"))
    assert places.at(profile, replace(project, country="Chile")) is None
    assert places.at(profile, replace(project, key="otro")) is None


def test_every_geology_row_belongs_to_a_project_and_reads_in_both_languages():
    known = {f"{c.key}/{p.key}" for c in companies.catalog().values() for p in c.projects}
    kinds = {**geology.models(), **places._rocks()["tipos"]}
    for key, row in places._rocks()["proyectos"].items():
        assert key in known, key
        assert "tipo" not in row or {"es", "en"} <= set(kinds[row["tipo"]]), key
        for field in ("zona", "rocas"):
            assert field not in row or row[field]["es"] and row[field]["en"], key
        if "recursos" in row:
            assert row["recursos"]["fuente"].startswith("https://"), key
            assert all(k in findings.RESOURCES and (mt or g or h)
                       for k, mt, g, h in row["recursos"]["filas"]), key


def test_geology_and_resources_of_a_project():
    profile = _profile("newmont")
    spot = next(p for p in places.payload(profile) if p["name"] == "Galore Creek")
    facts = dict(spot["facts"])
    assert facts["Tipo de depósito"] == "Pórfido de cobre y oro"
    assert facts["Recursos medidos e indicados"].startswith("598 Mt · 0,25 g/t Au, 0,46 % Cu")
    assert facts["Cifras de recursos"] == "Solo el 50 % de la compañía"
    assert spot["source"].startswith("https://newmont.com/") and "stake" not in spot
    project = next(p for p in profile.visible if p.name == "Galore Creek")
    assert places.geology_of(profile, replace(project, country="Chile")) == ([], "")


def test_geology_in_english():
    i18n.use("en")
    try:
        facts = dict(places.about("aldebaran-resources/altar")[0])
        assert facts["Deposit type"] == "Porphyry"
        assert facts["Inferred resources"] == "9,830 Mlb Cu, 1.71 Moz Au, 49.0 Moz Ag"
    finally:
        i18n.use("es")


def test_resources_go_with_their_project():
    sheet = australia.about("Australian Gold and Copper", [("AU", "AGC")])
    resource = sheet.resources[0]
    project = companies.Project(
        "x", f"{resource.place} Project", ("Plata",), "Australia", "Recurso definido", None, "",
        date(2026, 1, 1))
    other = replace(project, key="y", name="Otro")
    profile = companies.Profile("valor:1", None, (project, other), False)
    first, second = places.payload(profile, sheet)
    assert first["facts"][0][0] == "Recursos" and "Mt con" in first["facts"][0][1]
    assert second["facts"] == [] and first["at"] is None


def test_figures_from_the_last_analysis(client, session, user):  # noqa: F811
    study = {
        "tipo": "previabilidad", "proyecto": "Marimaca", "mes": "2025-09", "fuente": 1, "cita": "",
        "datos": [
            {"concepto": "van_despues", "valor": "425", "unidad": "M USD", "detalle": "",
             "cita": ""},
            {"concepto": "ley", "valor": "0.4", "unidad": "%", "detalle": "", "cita": ""},
        ],
    }
    session.add(Instrument(user_id=user.id, symbol="X", currency="CAD", asset_class="STK",
                           company_key="marimaca-copper"))
    session.add(Analysis(
        user_id=user.id, company_key="marimaca-copper", company="Marimaca Copper", status="done",
        share_price=3, currency="CAD", fx=1, provider="x", model="x",
        steps={"compania": {"estudios": [study]}}))
    session.commit()
    found = places.studied(session, user)["marimaca-copper"]
    spot = next(p for p in places.payload(_profile("marimaca-copper"), None, found)
                if p["name"] == "Marimaca")
    assert ["Valor actual neto, después de impuestos", "425 M USD"] in spot["facts"]
    assert not any("Ley" in name for name, _ in spot["facts"])
    _login(client)
    own = session.query(Instrument).one().id
    for page in (client.get(f"/compania/{own}").text, client.get("/ficha/marimaca-copper").text):
        block = re.search(r'id="spots">(.*?)</script>', page, re.S)
        assert block and any(x["at"] for x in json.loads(block[1]))
