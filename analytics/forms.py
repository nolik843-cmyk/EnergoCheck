from decimal import Decimal

from django import forms

from core.date_validation import date_input_attrs, validate_not_future_date


class PeriodForm(forms.Form):
    date_from = forms.DateField(
        label="С",
        widget=forms.DateInput(attrs=date_input_attrs(allow_future=False)),
    )
    date_to = forms.DateField(
        label="По",
        widget=forms.DateInput(attrs=date_input_attrs(allow_future=False)),
    )

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("date_from")
        end = cleaned.get("date_to")
        if start:
            validate_not_future_date(start)
        if end:
            validate_not_future_date(end)
        if start and end and end < start:
            raise forms.ValidationError("Конечная дата не может быть раньше начальной.")
        return cleaned


class EnergyBalanceForm(PeriodForm):
    supplied_kwh = forms.DecimalField(
        label="Поступило в сеть, кВт·ч",
        min_value=Decimal("0.001"),
        max_digits=16,
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
    )
