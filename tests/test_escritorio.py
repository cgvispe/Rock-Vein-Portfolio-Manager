"""Lo del lanzador de Windows que se puede probar sin Windows. El resto, en `probar.py`."""

import re
import runpy
from datetime import date, timedelta

import pytest

from escritorio import abrir


def _days(first: date, count: int) -> list[str]:
    return [f"diaria-{first + timedelta(n)}.dump" for n in range(count)]


def test_keeps_the_last_days_and_the_first_of_each_month():
    names = _days(date(2026, 1, 1), 400)
    left = sorted(set(names) - abrir.surplus(names))
    assert left[-14:] == names[-14:]
    firsts = [x for x in left if x.endswith("-01.dump")]
    assert len(firsts) == 12 and len(left) == 25


def test_keeps_five_of_each_reason_and_nothing_foreign_is_touched():
    names = [f"antes-de-{r}-2026-12-{d:02}-101010.dump" for r in ("actualizar", "restaurar")
             for d in range(1, 9)]
    gone = abrir.surplus([*names, "mia.dump", "foto.png"])
    assert len(gone) == 6 and all(re.search(r"-0[123]-101010", x) for x in gone)


@pytest.mark.parametrize("count", [0, 1, 14])
def test_a_few_copies_are_all_kept(count):
    assert abrir.surplus(_days(date(2026, 12, 1), count)) == set()


def test_the_password_never_goes_in_the_command_line():
    at, password = abrir.access("postgresql://rock:secreta@127.0.0.1:5999/rock")
    assert password == "secreta" and "secreta" not in at and "5999" in at


@pytest.mark.parametrize("before, after", [("", "Rock Vein"), ("The Rock/base", "The Rock"),
                                           ("The Rock/otra", "Rock Vein")])
def test_the_data_of_the_old_name_is_still_used(tmp_path, monkeypatch, before, after):
    if before:
        (tmp_path / before).mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert runpy.run_path(abrir.__file__)["HOME"] == tmp_path / after
