from decimal import Decimal

from django import forms

from consumers.models import Contract
from core.date_validation import date_input_attrs, validate_business_date, validate_not_future_date

from .models import Invoice, Payment, Tariff


class InvoiceCreateForm(forms.ModelForm):
    contract = forms.ModelChoiceField(
        queryset=Contract.objects.filter(status=Contract.Status.ACTIVE).select_related("supply_object"),
        required=False,
        label="Договор",
        help_text="Обязательно выберите договор, если у потребителя их несколько.",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    class Meta:
        model = Invoice
        fields = [
            "consumer",
            "contract",
            "billing_period",
            "previous_reading",
            "current_reading",
            "due_date",
        ]
        labels = {
            "consumer": "Потребитель",
            "billing_period": "Расчётный период",
            "previous_reading": "Предыдущее показание, кВт·ч",
            "current_reading": "Текущее показание, кВт·ч",
            "due_date": "Оплатить до",
        }
        widgets = {
            "consumer": forms.Select(attrs={"class": "form-select"}),
            "billing_period": forms.TextInput(attrs={"class": "form-control"}),
            "previous_reading": forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
            "current_reading": forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
            "due_date": forms.DateInput(attrs=date_input_attrs()),
        }

    def clean(self):
        cleaned_data = super().clean()
        previous = cleaned_data.get("previous_reading")
        current = cleaned_data.get("current_reading")
        consumer = cleaned_data.get("consumer")
        contract = cleaned_data.get("contract")
        if consumer and contract and contract.consumer_id != consumer.pk:
            self.add_error("contract", "Договор относится к другому потребителю.")
        if consumer and not contract and consumer.contracts.count() > 1:
            self.add_error("contract", "Выберите договор для этого счёта.")
        due = cleaned_data.get("due_date")
        if due:
            validate_business_date(due)
        if previous is not None and current is not None and current < previous:
            raise forms.ValidationError("Текущее показание не может быть меньше предыдущего.")
        return cleaned_data


class PaymentCreateForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["amount"]
        labels = {"amount": "Сумма оплаты, ₽"}
        widgets = {
            "amount": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
        }

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= Decimal("0.00"):
            raise forms.ValidationError("Сумма оплаты должна быть больше нуля.")
        return amount


class TariffForm(forms.ModelForm):
    class Meta:
        model = Tariff
        fields = ["name", "price_per_kwh", "valid_from", "valid_to", "is_active"]
        labels = {
            "name": "Название тарифа",
            "price_per_kwh": "Стоимость, ₽/кВт·ч",
            "valid_from": "Действует с",
            "valid_to": "Действует по",
            "is_active": "Активен",
        }
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "price_per_kwh": forms.NumberInput(attrs={"class": "form-control", "step": "0.0001"}),
            "valid_from": forms.DateInput(attrs=date_input_attrs()),
            "valid_to": forms.DateInput(attrs=date_input_attrs()),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean(self):
        cleaned_data = super().clean()
        valid_from = cleaned_data.get("valid_from")
        valid_to = cleaned_data.get("valid_to")
        if valid_from:
            validate_business_date(valid_from)
        if valid_to:
            validate_business_date(valid_to)
        if valid_from and valid_to and valid_to < valid_from:
            raise forms.ValidationError("Дата окончания тарифа не может быть раньше даты начала.")
        return cleaned_data


class InvoiceGenerationForm(forms.Form):
    contract = forms.ModelChoiceField(
        queryset=Contract.objects.filter(status=Contract.Status.ACTIVE).select_related("consumer", "supply_object"),
        label="Договор",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    period_start = forms.DateField(
        label="Начало периода",
        widget=forms.DateInput(attrs=date_input_attrs(allow_future=False)),
    )
    period_end = forms.DateField(
        label="Конец периода",
        widget=forms.DateInput(attrs=date_input_attrs(allow_future=False)),
    )
    due_date = forms.DateField(
        label="Оплатить до",
        widget=forms.DateInput(attrs=date_input_attrs()),
    )
    tariff = forms.ModelChoiceField(
        queryset=Tariff.objects.filter(is_active=True),
        required=False,
        label="Тариф (если не выбран — определяется автоматически)",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("period_start")
        end = cleaned.get("period_end")
        due = cleaned.get("due_date")
        if start:
            validate_not_future_date(start)
        if end:
            validate_not_future_date(end)
        if due:
            validate_business_date(due)
        if start and end and end < start:
            raise forms.ValidationError("Конец периода не может быть раньше начала.")
        if end and due and due < end:
            raise forms.ValidationError("Срок оплаты не может быть раньше конца периода.")
        return cleaned


class ReconciliationForm(forms.Form):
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
        date_from = cleaned.get("date_from")
        date_to = cleaned.get("date_to")
        if date_from:
            validate_not_future_date(date_from)
        if date_to:
            validate_not_future_date(date_to)
        if date_from and date_to and date_to < date_from:
            raise forms.ValidationError("Конечная дата не может быть раньше начальной.")
        return cleaned
