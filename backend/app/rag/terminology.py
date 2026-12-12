"""Терминология корпуса: обозначения сплавов, способы литья, единицы измерения.

Модуль нужен, чтобы поиск и проверка ответов понимали различия обозначений:
в ГОСТ 1583-93 одна и та же марка встречается как «АК8л(АЛ34)» и «АК8(АЛ34)»,
в каталогах РУСАЛа — как 6063 / 6063 MaxiFlow, а способы литья кодируются
буквами 3, В, К, Д. Все соответствия взяты из выданного корпуса.
"""
from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------------------
# Обозначения сплавов
# ---------------------------------------------------------------------------
# Алиасы литейных сплавов по ГОСТ 1583-93 (примечание к таблице 1:
# «В скобках указаны обозначения марок сплавов по ГОСТ 1583, ОСТ 48-178 и ТУ»).
CAST_ALLOY_ALIASES: dict[str, str] = {
    "ал2": "АК12",
    "ал4": "АК9ч",
    "ал4-1": "АК9пч",
    "ал34": "АК8л",
    "ал5": "АК5М",
    "ал5-1": "АК5Мч",
    "ал9": "АК7ч",
    "ал9-1": "АК7пч",
    "ал11": "АК7Ц9",
    "ал19": "АМ5",
    "ал22": "АМг11",
    "ал23": "АМг6",
    "ал23-1": "АМг6лч",
    "ал24": "АЦ4Мг",
    "ал27": "АМг10",
    "ал27-1": "АМг10ч",
    "ал28": "АМг5Мц",
    "ал29": "АМг7",
    "ал32": "АК8М",
    "вал10": "АМ4,5Кд",
}

ALLOY_FAMILY: dict[str, str] = {
    # литейные силумины
    "АК12": "Al-Si",
    "АК9": "Al-Si",
    "АК9ч": "Al-Si",
    "АК9пч": "Al-Si",
    "АК9с": "Al-Si",
    "АК8л": "Al-Si",
    "АК7": "Al-Si",
    "АК7ч": "Al-Si",
    "АК7пч": "Al-Si",
    "АК5М": "Al-Si-Cu",
    "АК5Мч": "Al-Si-Cu",
    "АК5М2": "Al-Si-Cu",
    "АК5М7": "Al-Si-Cu",
    "АК8М": "Al-Si-Cu",
    "АК6М2": "Al-Si-Cu",
    # деформируемые
    "6060": "Al-Mg-Si",
    "6063": "Al-Mg-Si",
    "6360": "Al-Mg-Si",
    "6005A": "Al-Mg-Si",
    "6061": "Al-Mg-Si",
    "6082": "Al-Mg-Si",
    "АД0": "Al",
    "А5Е": "Al",
    "А7Е": "Al",
    "А8": "Al",
    "АМг6": "Al-Mg",
    "АМг5": "Al-Mg",
    "АМ4,5Кд": "Al-Cu-Mn",
}

# Буквенные коды способов литья (примечание 2 к таблице 1 ГОСТ 1583-93)
CASTING_CODES: dict[str, str] = {
    "3": "литьё в песчаные формы",
    "В": "литьё по выплавляемым моделям",
    "К": "литьё в кокиль",
    "Д": "литьё под давлением",
    "ПД": "литьё под давлением",
    "КМ": "литьё в кокиль (кокиль-машина)",
    "ЗМ": "литьё в земляные (песчаные) формы",
    "ВМ": "литьё по выплавляемым моделям",
}

CASTING_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("песчан", "землян", "3 "), "3"),
    (("кокиль",), "К"),
    (("под давлен", "литьё под давлен", "литье под давлен"), "Д"),
    (("выплавляем",), "В"),
]

# ---------------------------------------------------------------------------
# Свойства и единицы
# ---------------------------------------------------------------------------
PROPERTY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "прочность": (
        "предел прочности",
        "временное сопротивление",
        "временное сопротивление разрыву",
        "σв",
        "uts",
        "прочности",
    ),
    "текучесть": ("предел текучести", "σт"),
    "удлинение": ("относительное удлинение", "пластичность"),
    "твердость": ("твёрдость", "твердость", "hb", "нв", "hw"),
    "свариваемость": ("свариваемость", "сварка", "сварк"),
    "коррозия": ("коррозионная стойкость", "коррозия", "коррозионн"),
    "химсостав": ("химический состав", "массовая доля", "состав"),
    "термообработка": ("термическая обработка", "термообработка", "закалка", "старение"),
    "литье": ("режим литья", "литьё", "литье", "кокиль", "песчаные формы"),
}

UNIT_KGF_MM2_TO_MPA = 9.80665

# Маршрутизация запроса по документам корпуса. Это не ответ, а подсказка
# поиску: какие документы в принципе могут содержать нужные сведения.
DOC_ROUTING: list[tuple[tuple[str, ...], tuple[str, ...], float]] = [
    (("кронштейн", "отливк", "литой", "литая", "литого", "литые", "литых",
      "литье", "литья", "литьё", "литейн", "кокиль", "песчан", "землян",
      "под давлен", "выплавляем", "чушк", "шихт"),
     ("gost1583",), 0.9),
    (("слиток", "биллет", "заготовк", "профил", "прессован", "экструз"),
     ("rusal_catalogue", "maxiflow6060", "maxiflow6063", "maxiflow6360"), 0.7),
    (("катанк", "проволок", "сварочн", "волочен"),
     ("rusal_katanka", "gost13843"), 0.8),
    (("фольг",), ("gost745",), 1.0),
    (("протектор",), ("gost26251",), 1.0),
    (("лигатур",), ("gostr53777",), 1.0),
    (("покрыти", "анодир", "гальван"), ("gost9301",), 0.9),
    (("растяжен", "образец", "испытан"), ("gost1497",), 0.5),
    (("первичн", "чушк", "алюминий"), ("gost11069",), 0.4),
    (("деформируем",), ("gost4784",), 0.8),
]


def route_documents(text: str) -> dict[str, float]:
    normalized = normalize_text(text)
    weights: dict[str, float] = {}
    for keywords, doc_ids, weight in DOC_ROUTING:
        if any(keyword in normalized for keyword in keywords):
            for doc_id in doc_ids:
                weights[doc_id] = max(weights.get(doc_id, 0.0), weight)
    return weights

_PROPERTY_STRENGTH = re.compile(
    r"(?P<value>\d{2,4}(?:[.,]\d+)?)\s*(?P<unit>МПа|мпа|кгс\s*/\s*мм\s*2|кгс/мм²|кг/мм²)",
    re.IGNORECASE,
)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = text.replace("ё", "е").replace("_", " ")
    return re.sub(r"\s+", " ", text).strip()


def normalize_number_token(token: str) -> str:
    token = token.replace("\u00a0", "").replace("\u2009", "").replace("\u202f", "")
    token = token.replace(" ", "")
    token = token.replace(",", ".")
    try:
        value = float(token)
    except ValueError:
        return token
    if value == int(value):
        return str(int(value))
    return f"{value:.4f}".rstrip("0").rstrip(".")


def extract_numbers(text: str) -> list[str]:
    """Числовые токены текста в нормализованном виде.

    Цифры внутри обозначений (АК8М3ч, Т5, А5Е) не считаются числовыми
    утверждениями — иначе проверка цитат ругалась бы на марки сплавов.
    """
    found = re.findall(
        r"(?<![А-Яа-яA-Za-z])\d+(?:[.,\u00a0\u2009\u202f ]\d+)*(?![А-Яа-яA-Za-z])", text
    )
    numbers = []
    for token in found:
        normalized = normalize_number_token(token)
        if normalized:
            numbers.append(normalized)
    return numbers


def parse_strength_requirements(text: str) -> list[dict]:
    """Требования вида «не менее 320 МПа» с пересчётом кгс/мм² → МПа."""
    normalized = normalize_text(text)
    results: list[dict] = []
    for match in _PROPERTY_STRENGTH.finditer(normalized):
        raw_value = match.group("value")
        unit = match.group("unit").replace("²", "2")
        try:
            value = float(raw_value.replace(",", "."))
        except ValueError:
            continue
        mpa = value
        converted = False
        if "кгс" in unit or "кг/" in unit:
            mpa = round(value * UNIT_KGF_MM2_TO_MPA, 2)
            converted = True
        results.append(
            {
                "raw": match.group(0),
                "value": value,
                "unit": unit,
                "mpa": mpa,
                "converted": converted,
            }
        )
    if results:
        return results
    # «прочность не менее 320» без единиц — распространённая формулировка
    loose = re.search(
        r"(?:прочност\w*|предел\w* прочност\w*)[^.\n]{0,40}?(\d{2,4})", normalized
    )
    if loose:
        value = float(loose.group(1))
        return [
            {
                "raw": loose.group(0),
                "value": value,
                "unit": "МПа (предполагается по контексту запроса)",
                "mpa": value,
                "converted": False,
                "assumed_unit": True,
            }
        ]
    return []


def detect_casting(text: str) -> str | None:
    normalized = normalize_text(text)
    for keywords, code in CASTING_KEYWORDS:
        for keyword in keywords:
            if keyword in normalized:
                return code
    return None


def _alloy_lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    for canonical in ALLOY_FAMILY:
        lookup[normalize_text(canonical)] = canonical
    for alias, canonical in CAST_ALLOY_ALIASES.items():
        lookup[normalize_text(alias)] = canonical
    return lookup


_ALLOY_LOOKUP = _alloy_lookup()


def detect_alloys(text: str) -> list[str]:
    """Находит упоминания марок (АК9ч, АЛ4, 6063, А5Е ...)."""
    normalized = normalize_text(text)
    found: list[str] = []
    for needle, canonical in sorted(_ALLOY_LOOKUP.items(), key=lambda item: -len(item[0])):
        if not needle:
            continue
        pattern = rf"(?<![а-яa-z0-9]){re.escape(needle)}(?![а-яa-z0-9])"
        if re.search(pattern, normalized) and canonical not in found:
            found.append(canonical)
    # Деформируемые марки 6xxx / 1xxx / 8xxx из каталогов
    for match in re.finditer(r"(?<![а-яa-z0-9])([1-8]\d{3})(?![а-яa-z0-9])", normalized):
        canonical = match.group(1)
        if canonical not in found:
            found.append(canonical)
    return found


def expand_query(text: str) -> str:
    """Дополняет запрос синонимами и эквивалентными обозначениями для поиска."""
    normalized = normalize_text(text)
    terms: list[str] = [normalized]
    for canonical, synonyms in PROPERTY_SYNONYMS.items():
        for synonym in synonyms:
            if synonym in normalized:
                terms.extend(f'"{synonym}"' for synonym in synonyms)
                break
    for canonical in detect_alloys(text):
        terms.append(f'"{normalize_text(canonical)}"')
        for alias, target in CAST_ALLOY_ALIASES.items():
            if target == canonical:
                terms.append(f'"{alias}"')
    casting = detect_casting(text)
    if casting:
        for code, label in CASTING_CODES.items():
            if code == casting:
                terms.append(f'"{normalize_text(label)}"')
    return " OR ".join(dict.fromkeys(terms))


# ---------------------------------------------------------------------------
# Алиасы для таблицы aliases
# ---------------------------------------------------------------------------
def build_aliases() -> list[tuple[str, str, str]]:
    aliases: list[tuple[str, str, str]] = []
    for alias, canonical in CAST_ALLOY_ALIASES.items():
        aliases.append((normalize_text(alias), canonical, "alloy"))
        aliases.append((normalize_text(canonical), canonical, "alloy"))
    for code, label in CASTING_CODES.items():
        aliases.append((normalize_text(label), code, "casting"))
    for canonical, synonyms in PROPERTY_SYNONYMS.items():
        for synonym in synonyms:
            aliases.append((normalize_text(synonym), canonical, "property"))
    aliases.append(("кгс/мм2", "МПа", "unit"))
    aliases.append(("кгс/мм²", "МПа", "unit"))
    return list(dict.fromkeys(aliases))
