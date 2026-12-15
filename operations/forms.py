from decimal import Decimal

from django import forms

from core.date_validation import date_input_attrs, validate_business_date

from .models import ConnectionApplication, NetworkObject, Repair


class NetworkObjectForm(forms.ModelForm):
    class Meta:
        model = NetworkObject
        fields = ["name", "address", "object_type", "status"]
        labels = {
            "name": "Название",
            "address": "Адрес",
            "object_type": "Тип объекта сети",
            "status": "Статус",
        }
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "address": forms.TextInput(attrs={"class": "form-control"}),
            "object_type": forms.TextInput(attrs={"class": "form-control"}),
            "status": forms.Select(attrs={"class": "form-select"}),
        }


class RepairForm(forms.ModelForm):
    class Meta:
        model = Repair
        fields = [
            "network_object", "title", "description", "planned_start", "planned_end",
            "priority", "responsible",
        ]
        labels = {
            "network_object": "Объект сети",
            "title": "Наименование работ",
            "description": "Описание",
            "planned_start": "Плановая дата начала",
            "planned_end": "Плановая дата окончания",
            "priority": "Приоритет",
            "responsible": "Ответственный",
        }
        widgets = {
            "network_object": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "planned_start": forms.DateInput(attrs=date_input_attrs()),
            "planned_end": forms.DateInput(attrs=date_input_attrs()),
            "priority": forms.Select(attrs={"class": "form-select"}),
            "responsible": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.required = True
            field.label = f"{field.label} (обязательно)"

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("planned_start")
        end = cleaned.get("planned_end")
        if start:
            validate_business_date(start)
        if end:
            validate_business_date(end)
        if start and end and end < start:
            raise forms.ValidationError("Дата окончания ремонта не может быть раньше начала.")
        return cleaned


class ConnectionApplicationForm(forms.Form):
    requested_power_kw = forms.DecimalField(
        label="Запрашиваемая мощность, кВт",
        min_value=Decimal("0.01"),
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )
    address = forms.CharField(
        label="Адрес подключения",
        max_length=255,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    notes = forms.CharField(
        label="Комментарий",
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )


class ConnectionReviewForm(forms.ModelForm):
    class Meta:
        model = ConnectionApplication
        fields = ["status", "estimated_cost", "technical_conditions", "decision_comment"]
        labels = {
            "status": "Статус",
            "estimated_cost": "Предварительная стоимость, ₽",
            "technical_conditions": "Технические условия",
            "decision_comment": "Комментарий по решению",
        }
        widgets = {
            "status": forms.Select(attrs={"class": "form-select"}),
            "estimated_cost": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "technical_conditions": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "decision_comment": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def clean_estimated_cost(self):
        value = self.cleaned_data["estimated_cost"]
        if value < Decimal("0.00"):
            raise forms.ValidationError("Стоимость не может быть отрицательной.")
        return value
