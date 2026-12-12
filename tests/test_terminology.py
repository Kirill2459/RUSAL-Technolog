from __future__ import annotations

from backend.app.rag.facts import (
    ak9ch_heat_treatment,
    billet_plants_for_diameter,
    candidates,
    parse_table2,
    treatment_label,
)
from backend.app.rag.terminology import (
    detect_alloys,
    detect_casting,
    extract_numbers,
    normalize_text,
    parse_strength_requirements,
)


def test_strength_conversion_from_kgf() -> None:
    requirements = parse_strength_requirements("прочность не менее 40 кгс/мм²")
    assert requirements
    assert requirements[0]["mpa"] == 392.27
    assert requirements[0]["converted"] is True


def test_strength_from_mpa() -> None:
    requirements = parse_strength_requirements("предел прочности не менее 320 МПа")
    assert requirements[0]["mpa"] == 320
    assert requirements[0]["converted"] is False


def test_alloy_aliases() -> None:
    assert "АК9ч" in detect_alloys("нужен сплав АК9ч (АЛ4)")
    assert "АК9ч" in detect_alloys("марка АЛ4")
    assert "6063" in detect_alloys("слиток 6063")
    assert "АК8л" in detect_alloys("АК8л(АЛ34)")


def test_casting_detection() -> None:
    assert detect_casting("литьё в песчаные формы") == "3"
    assert detect_casting("отливка в кокиль") == "К"
    assert detect_casting("литьё под давлением") == "Д"
    assert detect_casting("нужен сплав") is None


def test_numbers_ignore_alloy_digits() -> None:
    numbers = extract_numbers("Сплав АК8М3ч при Т5 даёт 333 МПа (34,0 кгс/мм²)")
    assert "333" in numbers
    assert "34" in numbers
    assert "8" not in numbers
    assert "5" not in numbers


def test_route_documents_for_katanka() -> None:
    from backend.app.rag.terminology import route_documents

    routes = route_documents("нужна катанка 9,5 мм для сварочной проволоки")
    assert "rusal_katanka" in routes
    assert "gost13843" in routes


def test_table2_has_expected_rows() -> None:
    rows = parse_table2()
    assert len(rows) > 100
    chill = [row for row in rows if row.alloy == "АК8л" and row.casting == "К"]
    assert any(row.mpa == 333 for row in chill)
    sand = candidates(rows, 380, "3")
    assert not sand["pool_empty"]
    assert any(row.alloy.startswith("АМ4,5Кд") and row.mpa in (392, 421) for row in sand["options"])


def test_treatment_label() -> None:
    assert "Т6" in treatment_label("Тб")
    assert treatment_label("Т5") == "Т5"


def test_billet_plants_254() -> None:
    plants, length_mm = billet_plants_for_diameter(254)
    assert "Саяногорск" in plants
    assert "Красноярск" in plants
    assert length_mm == 7000


def test_ak9ch_heat_treatment() -> None:
    info = ak9ch_heat_treatment()
    assert info["found"] is True
    assert info["quench_temp"] == "535±5"
    assert info["quench_hours"] == "2-6"
    assert info["aging_temp"] == "175±5"
    assert info["aging_hours"] == "10-15"
    assert normalize_text("535±5") in normalize_text(info["raw"])
