"""Разбор секции CarSetup в плоские пути параметров."""

from __future__ import annotations

from pathlib import Path

from iracing_coach.setup import SetupParam, parse_setup

FIXTURE = Path(__file__).parent / "fixtures" / "car_setup.txt"


def _by_path(params: list[SetupParam]) -> dict[str, SetupParam]:
    return {p.path: p for p in params}


def test_nested_keys_become_dotted_paths():
    params = _by_path(parse_setup(FIXTURE.read_text()))
    assert "Chassis.LeftFront.Camber" in params
    assert "TiresAero.LeftFrontTire.StartingPressure" in params
    # Ветвь без значения сама параметром не становится — только её листья.
    assert "Chassis" not in params
    assert "Chassis.LeftFront" not in params


def test_number_and_unit_are_split():
    params = _by_path(parse_setup(FIXTURE.read_text()))

    camber = params["Chassis.LeftFront.Camber"]
    assert camber.raw == "-3.5 deg"
    assert camber.value == -3.5
    assert camber.unit == "deg"

    pressure = params["TiresAero.LeftFrontTire.StartingPressure"]
    assert pressure.value == 137.0
    assert pressure.unit == "kPa"


def test_percent_and_compound_units():
    params = _by_path(parse_setup(FIXTURE.read_text()))

    cross = params["Chassis.Front.CrossWeight"]
    assert cross.value == 50.0
    assert cross.unit == "%"

    spring = params["Chassis.LeftFront.SpringRate"]
    assert spring.value == 175.0
    assert spring.unit == "N/mm"


def test_signed_and_bare_numbers():
    params = _by_path(parse_setup(FIXTURE.read_text()))

    toe = params["Chassis.LeftRear.ToeIn"]
    assert toe.value == 0.10
    assert toe.raw == "+0.10 deg"

    # Безразмерное число: значение есть, единицы нет.
    blades = params["Chassis.Front.ArbBlades"]
    assert blades.value == 3.0
    assert blades.unit == ""


def test_non_numeric_and_multivalue_keep_raw_without_value():
    params = _by_path(parse_setup(FIXTURE.read_text()))

    # Режим — не число: raw сохраняется, value None.
    arb = params["Chassis.Front.ArbSize"]
    assert arb.raw == "Medium"
    assert arb.value is None
    assert arb.unit == ""

    # Перечисление температур по ширине протектора — не одиночное число.
    temps = params["TiresAero.LeftFrontTire.LastTempsOMI"]
    assert temps.raw == "79C, 84C, 88C"
    assert temps.value is None
    assert temps.unit == ""


def test_missing_section_is_empty_not_error():
    assert parse_setup("---\nWeekendInfo:\n TrackName: x\n...\n") == []
    assert parse_setup("") == []
