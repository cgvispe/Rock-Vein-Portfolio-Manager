"""Recursos y sondeos de Geoscience Australia en la ficha de una compañía."""

from cartera import australia, companies, i18n

from .test_web import _login, client  # noqa: F401


def test_every_row_can_be_shown():
    data = australia._data()
    assert len(data["recursos"]) > 60 and len(data["sondeos"]) > 200
    for x in data["recursos"] + data["sondeos"]:
        found = australia.about(x["compania"], [tuple(v) for v in x["valores"]])
        assert found and (found.resources or found.holes), x
        assert all(s.startswith("https://www.ga.gov.au/") for s in found.sources)
    for r in data["recursos"]:
        assert r["ley"] and all(" @ " in g for g in r["ley"]) and r["contenido"], r


def test_needs_the_symbol_and_the_name():
    assert australia.about("Great Boulder Resources", [("AU", "GBR")])
    assert australia.about("GREAT BOULDER RESOURCES LTD", [("US", "ZZZ")])  # nombre completo
    assert australia.about("GBR", [("AU", "GBR")])  # apunte manual sin nombre
    assert australia.about("Compañía Ficticia", [("AU", "GBR")]) is None  # símbolo reutilizado
    assert australia.about("Great Boulder Resources", [("CA", "GBR")])
    assert australia.about("Resources", [("AU", "ZZZ")]) is None
    assert australia.about("", [("CA", "GBR")]) is None


def test_figures_follow_the_language():
    raw = "1,780 Mt @ 1.65% Cu from 104.5 m"
    try:
        i18n.use("es")
        assert australia.written(raw) == "1.780 Mt con 1,65 % Cu desde 104,5 m"
        i18n.use("en")
        assert australia.written(raw) == "1,780 Mt at 1.65% Cu from 104.5 m"
    finally:
        i18n.use("es")


def test_on_the_company_page(client):  # noqa: F811
    _login(client)
    page = client.get("/ficha/great-boulder-resources").text
    assert "Recursos y sondeos en Australia" in page and "2,58 Mt con 0,9 g/t Au" in page
    assert "CC BY 4.0" in page and "Commonwealth of Australia" in page
    assert "Recursos y sondeos" not in client.get("/ficha/antofagasta").text


def test_a_public_register_is_not_the_company_website():
    """Los análisis leen `sites`: un registro del Gobierno no es la web de la compañía."""
    public = [
        (c, p) for c in companies.catalog().values() for p in c.projects if p.stage_source
    ]
    assert public
    for company, project in public:
        assert project.stage != "Sin dato" and project.stage_source.startswith("https://")
        assert not any(s.endswith("gov.au") for s in company.sites), company.key
