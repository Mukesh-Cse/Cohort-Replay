"""Normalizations used by the four-file clinical import."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

RULES_VERSION = "2026.2"
HBA1C_CODE = "4548-4"
INGREDIENT_SEPARATOR = " / "
PACKAGE_PREFIX = re.compile(r"^(?:abuse-deterrent\s+|nda\d+\s+|\d+(?:\.\d+)?\s*(?:hr|ml|actuat)\b\s*)+")
STRENGTH = re.compile(r"\s+\d+(?:[./]\d+)*\s*(?:mg|mcg|unt|g|meq|%)\b")
BRAND_INGREDIENTS = {
    "camila": ("norethindrone",),
    "errin": ("norethindrone",),
    "estrostep fe": ("ethinyl estradiol", "norethindrone acetate"),
    "jolivette": ("norethindrone",),
    "kyleena": ("levonorgestrel",),
    "levora": ("ethinyl estradiol", "levonorgestrel"),
    "liletta": ("levonorgestrel",),
    "mirena": ("levonorgestrel",),
    "natazia": ("dienogest", "estradiol valerate"),
    "norinyl": ("mestranol", "norethindrone"),
    "nuvaring": ("ethinyl estradiol", "etonogestrel"),
    "ortho tri-cyclen": ("ethinyl estradiol", "norgestimate"),
    "pulmozyme": ("dornase alfa",),
    "seasonique": ("ethinyl estradiol", "levonorgestrel"),
    "trinessa": ("ethinyl estradiol", "norgestimate"),
    "verzenio": ("abemaciclib",),
    "yaz": ("drospirenone", "ethinyl estradiol"),
}
INGREDIENT_ALIASES = {
    "cyclosporine modified": "cyclosporine",
    "metformin hydrochloride": "metformin",
    "metformin hcl": "metformin",
    "nicotine transdermal patch": "nicotine",
    "nitrofurantoin macrocrystals": "nitrofurantoin",
}
ISO_EVENT = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?")


def calendar_day(value: str) -> date:
    if not ISO_EVENT.fullmatch(value):
        raise ValueError("invalid_date")
    try:
        if len(value) > 10:
            datetime.fromisoformat(value)
        return date.fromisoformat(value[:10])
    except ValueError:
        raise ValueError("invalid_date") from None


def drug_ingredients(description: str) -> tuple[str, ...]:
    generic = " ".join(description.casefold().split())
    for label, ingredients in BRAND_INGREDIENTS.items():
        if generic == label or generic.startswith((f"{label} ", f"{label}(")):
            return ingredients
    without_brand = re.sub(r"\s*\[[^\]]+\]", "", generic)
    without_brand = PACKAGE_PREFIX.sub("", without_brand)
    # A slash separating ingredients has spaces, unlike a dose unit such as mg/ml.
    if without_brand == "acetaminophen/hydrocodone":
        without_brand = "acetaminophen / hydrocodone"
    ingredients = []
    for component in without_brand.split(INGREDIENT_SEPARATOR):
        candidate = " ".join(STRENGTH.split(component, maxsplit=1)[0].split())
        if candidate:
            ingredients.append(INGREDIENT_ALIASES.get(candidate, candidate))
    return tuple(sorted(set(ingredients)))


def lab_unit(value: str) -> str:
    normalized = " ".join(value.split())
    if normalized.casefold() in {"%", "percent", "percentage"}:
        return "%"
    return normalized


def lab_number(value: str) -> Decimal:
    try:
        number = Decimal(value)
        if not number.is_finite() or abs(number) >= Decimal("1e12"):
            raise ValueError("invalid_lab_value")
        quantized = number.quantize(Decimal("0.000000000001"))
        if number != quantized:
            raise ValueError("unsupported_lab_precision")
        return quantized
    except InvalidOperation:
        raise ValueError("invalid_lab_value") from None


def numeric_lab(code: str, value: str, unit: str) -> tuple[Decimal, str]:
    number = lab_number(value)
    if code == "10834-0" and unit == "g/dL":
        return lab_number(str(number * 10)), "g/L"
    if code in {"6768-6", "1742-6", "1920-8"} and unit == "[iU]/L":
        return number, "U/L"
    return number, unit
