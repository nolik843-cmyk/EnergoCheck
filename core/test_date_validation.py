from datetime import date, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from core.date_validation import MAX_BUSINESS_DATE, validate_business_date, validate_not_future_date
from consumers.services import validate_reading_date
from employee.forms import MeterReadingForm
from operations.forms import RepairForm


def test_far_future_business_date_is_rejected():
    with pytest.raises(ValidationError, match="2100"):
        validate_business_date(date(7217, 2, 21))


def test_future_actual_date_is_rejected():
    with pytest.raises(ValidationError, match="не может быть позже текущей"):
        validate_not_future_date(timezone.localdate() + timedelta(days=1))


def test_meter_reading_date_rejects_year_7217():
    with pytest.raises(ValidationError):
        validate_reading_date(date(7217, 2, 21), None)


def test_meter_reading_widget_limits_date_to_today():
    form = MeterReadingForm()
    assert form.fields["reading_date"].widget.attrs["max"] == timezone.localdate().isoformat()


def test_repair_widget_allows_planning_only_to_business_limit():
    form = RepairForm()
    assert form.fields["planned_start"].widget.attrs["max"] == MAX_BUSINESS_DATE.isoformat()
    assert form.fields["planned_end"].widget.attrs["max"] == MAX_BUSINESS_DATE.isoformat()
