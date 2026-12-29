from dataclasses import replace
from decimal import Decimal

import pytest

from cartera import valuation
from cartera.valuation import ValuationError

# Un proyecto que se calcula a mano: invierte 100 en un año y gana 60 al año durante tres.
SIMPLE = {
    "price": "10", "production": "10;10;10", "cost": "4", "royalty": "0", "capex": "100",
    "sustaining": "0", "closure": "0", "build": "1", "wait": "0", "tax": "0", "losses": "0",
    "depreciation": "3", "discount": "0", "cash": "20", "corporate": "5", "shares": "10",
    "share_price": "5", "fx": "2", "debt": "50", "interest": "10", "issue_discount": "0",
}


def test_value_by_hand():
    r = valuation.value(valuation.read(SIMPLE))
    assert r.project == 80  # 3 × 60 − 100
    assert r.overheads == 20  # 5 al año durante 4 años
    assert r.nav == 80 and r.per_share == 16  # 80 / 10 acciones × 2
    # Hacen falta 100 + 2,5 de intereses + 5 de gastos − 20 de caja − 50 de préstamo.
    assert r.need == Decimal("37.5")
    assert r.raised == Decimal("37.5") / Decimal("0.95")
    new = r.raised / Decimal("2.5")  # 5 en la divisa de la acción son 2,5 USD
    assert r.dilution == new / (10 + new)
    assert r.per_share_after == (80 + Decimal("37.5")) / (10 + new) * 2


def test_tax_uses_depreciation_and_losses(monkeypatch):
    monkeypatch.setattr(valuation, "INFLATION", Decimal(0))
    x = replace(valuation.read(SIMPLE), tax=Decimal(25), depreciation=2, losses=Decimal(30))
    # Beneficio 10, 10 y 60; las pérdidas previas cubren 20 y luego 10 más.
    assert [round(f, 6) for _, f in valuation.flows(x)] == [-100, 60, 60, Decimal("47.5"), 0]


def test_inflation_eats_what_is_left_to_deduct(monkeypatch):
    monkeypatch.setattr(valuation, "INFLATION", Decimal(1))  # los precios se doblan cada año
    x = replace(valuation.read(SIMPLE), tax=Decimal(25), depreciation=2)
    # La obra se paga a los 0,5 años. De los 50 que resta cada año quedan 25 y luego 12,5.
    assert [f for _, f in valuation.flows(x)] == [
        -100, Decimal("51.25"), Decimal("48.125"), 45, 0]
    # Unas pérdidas de 40 cubren 20 al año. Se usan 10, y de lo que sobra quedan 5 un año después.
    profits = [(Decimal(1), Decimal(10)), (Decimal(2), Decimal(10))]
    assert valuation._taxes(profits, Decimal(40), Decimal(0), Decimal(100)) == (0, 5, 0)


def test_money_to_get_started_comes_back_at_the_end():
    x, plain = (valuation.read({**SIMPLE, "discount": "10", **c}) for c in ({"working": "15"}, {}))
    r = valuation.value(x)
    assert r.moves[1] == (1, -15) and r.moves[-1] == (Decimal("4.5"), 15)
    assert sum(f for _, f in r.moves) == 80  # sin descontar, da igual
    assert r.project < valuation.value(plain).project
    assert r.need == valuation.value(plain).need + 15
    producing = valuation.read({**SIMPLE, "build": "0", "capex": "0", "working": "15"})
    assert sum(f for _, f in valuation.flows(producing)[:2]) == 60  # ya está puesto


def test_options_bring_their_money():
    r = valuation.value(valuation.read({**SIMPLE, "exercise": "10"}))
    assert r.per_share == 18 and r.need == Decimal("37.5")  # no se cuenta para la obra
    x = valuation.read({**OIL, "exercise": "3"})
    assert valuation.value(x).nav == 52 - 6 + 1 + 3 - 1
    before = valuation.paid_multiple(valuation.read(OIL))
    assert before and valuation.paid_multiple(x) < before


def test_the_project_when_it_starts():
    start = valuation.at_start(valuation.read({**SIMPLE, "working": "20"}))
    # Invierte 120 y gana 60 al año: dos años. Queda por cobrar 180 y los 20 del arranque.
    assert start and (start.today, start.then, start.back) == (80, 200, 2)
    poor = valuation.at_start(valuation.read({**SIMPLE, "capex": "500"}))
    assert poor and poor.back is None
    assert valuation.at_start(valuation.read({**SIMPLE, "build": "0", "capex": "0"})) is None
    assert valuation.at_start(valuation.read(OIL)) is None


def test_discount_and_solvers():
    x = replace(valuation.read(SIMPLE), discount=Decimal(8), tax=Decimal(25))
    moves = valuation.flows(x)
    rate = valuation.irr(moves)
    assert rate and abs(valuation.present(moves, rate)) < Decimal("0.0001")
    price = valuation.implied_price(x)
    assert price
    there = valuation.value(replace(x, price=price)).per_share
    assert abs(there - x.share_price) < Decimal("0.001")
    table = valuation.grid(x)
    assert table[2][1][2] == valuation.value(x).per_share
    assert table[4][1][0] > table[2][1][2] > table[0][1][4]


def test_form_round_trip():
    x = valuation.read({**SIMPLE, "price": "4,3", "cost": "1,5; 2; 2,25"})
    assert x.price == Decimal("4.3") and x.cost[2] == Decimal("2.25")
    assert valuation.read(dict(valuation.write(x))) == x


@pytest.mark.parametrize("name, value", [
    ("price", "0"), ("price", "abc"), ("price", ""), ("tax", "100"), ("shares", "-1"),
    ("production", "0;0"), ("production", ";".join("1" * 61)), ("cost", "1;2"), ("build", "1,5"),
    ("build", "31"), ("capex", "1e9"), ("fx", float("nan")), ("production", []),
])
def test_bad_inputs_are_explained(name, value):
    with pytest.raises(ValuationError):
        valuation.read({**SIMPLE, name: value})


def test_a_mine_already_producing():
    x = valuation.read({
        **SIMPLE, "build": "0", "capex": "0", "cash": "-50", "debt": "0", "other": "30",
        "discount": "10",
    })
    assert x.producing
    # El primer año cobra a mitad de año: no se retrasa por una obra que no existe.
    assert valuation.flows(x)[:2] == [(0, 0), (Decimal("0.5"), 60)]
    r = valuation.value(x)
    assert r.irr is None and r.need == r.raised == r.dilution == 0
    assert r.nav == r.project - 50 + 30 - r.overheads and r.per_share_after == r.per_share
    table = valuation.grid(x)  # las columnas pasan a ser el coste
    assert table[2][1][0] > table[2][1][2] > table[2][1][4]


def test_money_due_without_works_is_paid_at_once():
    x = valuation.read({**SIMPLE, "build": "0"})
    assert valuation.flows(x)[0] == (0, -100) and not x.producing
    assert valuation.value(x).need == 100 - 20 - 50


@pytest.mark.parametrize("groups, names", [
    (valuation.GROUPS, valuation.LABELS), (valuation.OIL_GROUPS, valuation.OIL_LABELS)])
def test_the_form_asks_for_every_assumption(groups, names):
    """Lo que falte en el formulario se perdería al recalcular."""
    assert sorted(n for group in groups.values() for n in group) == sorted(names)


def test_older_analyses_have_no_other_projects():
    assert valuation.read(SIMPLE).other == 0


def test_return_is_only_computed_when_asked(monkeypatch):
    """Es lo más lento de las cuentas, y buscar el precio del metal repite el valor 40 veces."""
    asked = []
    real = valuation.irr
    monkeypatch.setattr(valuation, "irr", lambda moves: asked.append(1) or real(moves))
    x = valuation.read(SIMPLE)
    assert valuation.implied_price(x) and valuation.grid(x) and asked == []
    result = valuation.value(x)
    assert result.irr == result.irr == real(valuation.flows(x)) and len(asked) == 1


# --- Petroleras ---

# Dos años de plan con 2.000 barriles al día y después la mitad cada año, hasta 2 millones.
OIL = {
    "oil_price": "70", "gas_price": "5", "gas": "50", "rate": "2;2", "decline": "50",
    "reserves": "2", "cost": "10", "fixed": "0", "royalty": "10", "drilling": "8;4",
    "closure": "3", "tax": "0", "losses": "0", "discount": "0", "cash": "-6", "other": "1",
    "corporate": "1", "shares": "10", "share_price": "2", "fx": "1",
}


def test_oil_by_hand():
    x = valuation.read(OIL)
    assert x.price == 50  # 70 por medio barril y 6 × 5 por el otro medio en gas
    years = x.by_year()
    assert [y.volume for y in years] == [
        Decimal("0.73"), Decimal("0.73"), Decimal("0.365"), Decimal("0.175")]
    assert [y.drilling for y in years] == [8, 4, 0, 0]
    r = valuation.value(x)
    # 2 millones de barriles a 50 × 0,9 − 10, menos 12 de pozos y 3 de abandono.
    assert r.project == 55
    assert r.nav == 55 - 6 + 1 - 4 and r.per_share == Decimal("4.6")
    assert not r.need


def test_fixed_costs_end_the_field_before_the_reserves():
    x = replace(valuation.read(OIL), fixed=Decimal(100), reserves=Decimal(9))
    # Cada dos años la producción baja a la cuarta parte y el coste fijo a la mitad: el barril
    # cuesta el doble. Con 40 aún gana 5; el siguiente costaría 56,6 y solo deja 45.
    costs = [y.cost for y in x.by_year()]
    assert costs[1] == 10 and costs[3] == 20 and costs[5] == 40 and len(costs) == 6
    dearer = valuation.at(x, Decimal(100))
    assert dearer.price == 100 and dearer.oil_price == (140,)
    assert len(dearer.by_year()) == 8


def test_prices_by_year_and_hedges_at_the_same_price():
    x = valuation.read({**OIL, "gas_price": "10;5", "oil_price": "70"})
    assert [y.price for y in x.by_year()] == [65, 50, 50, 50] and x.price == 50
    assert valuation.at(x, Decimal(25)).gas_price == (5, Decimal("2.5"))
    assert [y.price for y in valuation.flat(x, Decimal(25)).by_year()] == [25] * 4
    hedged = valuation.read({
        **OIL, "gas_price": "10;5", "gas_hedged": "50;20", "gas_hedge": "8;8",
        "oil_hedged": "10", "oil_hedge": "80",
    })
    # Primer año: 0,73 × (½ × 6 × 50 % × (8 − 10) + ½ × 10 % × (80 − 70)). Pierde.
    assert [y.hedge for y in hedged.by_year()] == [
        Decimal("0.73") * Decimal("-2.5"), Decimal("0.73") * Decimal("1.8"), 0, 0]
    # Si el precio baja, la cobertura gana: amortigua la caída.
    fall = [
        valuation.value(v).per_share - valuation.value(valuation.at(v, Decimal(25))).per_share
        for v in (x, hedged)
    ]
    assert fall[1] < fall[0]


def test_closure_is_paid_along_the_way_and_lowers_the_tax():
    x = replace(valuation.read(OIL), tax=Decimal(50))
    # Beneficios: 17,55, 21,55, 12,775 y 6,125, es decir, 58. Menos 3 de abandono, a la mitad.
    assert valuation.value(x).project == Decimal("27.5")
    half = replace(x, spread=Decimal(50))
    assert sum(y.closure for y in half.by_year()) == Decimal("1.5")
    assert valuation.value(half).project == Decimal("27.5")  # sin descuento, da igual cuándo
    # Un cierre enorme solo recupera el impuesto de los tres últimos años.
    last = valuation.years(replace(x, closure=Decimal(100)))[-1]
    assert (last.operating, last.spent) == (Decimal("20.225"), 100)


def test_comparison_with_a_published_value():
    x = replace(valuation.read(OIL), tax=Decimal(50), discount=Decimal(8))
    same = valuation.like_published(x, Decimal(50), Decimal(0), taxed=False)
    assert same == 55
    assert valuation.like_published(x, Decimal(50), Decimal(0), taxed=True) == Decimal("27.5")
    mine = replace(valuation.read(SIMPLE), wait=Decimal(2), discount=Decimal(8))
    assert valuation.like_published(mine, Decimal(10), Decimal(0), taxed=True) == 80


def test_multiples():
    x = valuation.read(OIL)
    # El primer año deja 25,55 menos 1 de gastos generales; la empresa cuesta 20 más 6 de deuda.
    assert valuation.paid_multiple(x) == Decimal(26) / Decimal("24.55")
    assert valuation.at_multiple(x, Decimal(2)) == (Decimal("49.1") - 6) / 10
    assert valuation.paid_multiple(valuation.read(SIMPLE)) is None  # aún no produce


def test_company_plan_by_hand():
    x = replace(valuation.read(OIL), spread=Decimal(100))
    plan = valuation.company_plan(
        x, (Decimal(2), Decimal(4)), (Decimal(8), Decimal(8)), (Decimal(10),) * 2, Decimal(3))
    # 25,55 y 51,1 de margen, 1 de gastos al año, 16 de pozos y la mitad del abandono de 3.
    assert plan.years == 2 and plan.flow == Decimal("50.1")
    assert plan.cash == -6 + Decimal("76.65") - 2 - 16 - Decimal("1.5")
    assert plan.per_share == (3 * plan.flow + plan.cash + 1) / 10
    assert plan.closure == Decimal("0.15")


def test_older_oil_analyses_have_no_hedges():
    x = valuation.read(OIL)
    assert isinstance(x, valuation.Oil) and x.spread == 0
    assert not any(y.hedge for y in x.by_year())


def test_oil_solvers_and_form():
    x = valuation.read(OIL)
    price = valuation.implied_price(x)
    assert price and abs(
        valuation.value(valuation.at(x, price)).per_share - x.share_price) < Decimal("0.001")
    table = valuation.grid(x)
    assert table[2][1][2] == valuation.value(x).per_share
    assert table[4][1][0] > table[2][1][2] > table[0][1][4]
    assert valuation.read(valuation.write(x)) == x


@pytest.mark.parametrize("changes, message", [
    ({"reserves": "1"}, "más que las reservas"), ({"rate": "2;0"}, "último año"),
    ({"gas": "101"}, "100 % como máximo"), ({"decline": "0"}, "mayor que cero"),
    ({"drilling": "1;2;3"}, "uno por año"), ({"oil_price": "0", "gas": "0"}, "mayor que cero"),
    ({"fixed": ""}, "parte fija"), ({"spread": "101"}, "100 % como máximo"),
    ({"gas_hedged": "20;30", "gas_hedge": "5"}, "tantos años"),
    ({"gas_hedged": "20;130", "gas_hedge": "5;5"}, "100 % como máximo"),
])
def test_bad_oil_assumptions(changes, message):
    with pytest.raises(ValuationError, match=message):
        valuation.read({**OIL, **changes})
