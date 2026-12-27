"""Normalizations used by the four-file clinical import."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

RULES_VERSION = "2026.1"
HBA1C_CODE = "4548-4"
METFORMIN = re.compile(r"\bmetformin\b", re.IGNORECASE)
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


def drug_ingredient(description: str) -> str:
    # Preserve the match for combination products that contain metformin.
    if METFORMIN.search(description):
        return "metformin"
    # Use Synthea's RxNorm description as the fallback vocabulary label.
    # A full RxNorm ingredient expansion is outside this import's scope.
    return " ".join(description.casefold().split())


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
