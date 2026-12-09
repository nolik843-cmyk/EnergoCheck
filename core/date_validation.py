from __future__ import annotations

from datetime import date

from django.core.exceptions import ValidationError
from django.utils import timezone


MIN_BUSINESS_DATE = date(1900, 1, 1)
MAX_BUSINESS_DATE = date(2100, 12, 31)


def validate_business_date(value: date) -> None:
    if value < MIN_BUSINESS_DATE:
        raise ValidationError("Дата должна быть не раньше 1 января 1900 года.")
    if value > MAX_BUSINESS_DATE:
        raise ValidationError("Дата должна быть не позже 31 декабря 2100 года.")


def validate_not_future_date(value: date) -> None:
    validate_business_date(value)
    today = timezone.localdate()
    if value > today:
        raise ValidationError(f"Дата не может быть позже текущей ({today:%d.%m.%Y}).")


def date_input_attrs(*, allow_future: bool = True) -> dict[str, str]:
    maximum = MAX_BUSINESS_DATE if allow_future else timezone.localdate()
    return {
        "class": "form-control",
        "type": "date",
        "min": MIN_BUSINESS_DATE.isoformat(),
        "max": maximum.isoformat(),
    }
