from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm, UsernameField
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from consumers.models import Consumer, Contract, Meter, SupplyObject
from consumers.services import validate_reading_date
from core.date_validation import date_input_attrs, validate_business_date, validate_not_future_date

User = get_user_model()


class ConsumerAccessForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username",)
        labels = {"username": "Логин"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class ConsumerPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class ConsumerLoginForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("username",)
        labels = {"username": "Логин"}
        field_classes = {"username": UsernameField}
        widgets = {"username": forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"})}

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Этот логин уже занят.")
        return username


class MeterPhotoField(forms.ImageField):
    max_bytes = 10 * 1024 * 1024
    size_error = "Выберите фотографию размером до 10 МБ."

    def __init__(self):
        super().__init__(
            label="Фотография счётчика",
            widget=forms.ClearableFileInput(attrs={
                "class": "form-control", "accept": "image/*",
                "data-max-bytes": self.max_bytes, "data-max-error": self.size_error,
            }),
        )

    def clean(self, data, initial=None):
        if getattr(data, "size", 0) > self.max_bytes:
            raise ValidationError(self.size_error)
        return super().clean(data, initial)


class OCRCheckForm(forms.Form):
    meter = forms.ModelChoiceField(
        label="Прибор для сравнения",
        queryset=Meter.objects.select_related("supply_object__consumer").order_by("serial_number"),
        required=False,
        empty_label="Без предыдущего показания",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    photo = MeterPhotoField()


class AnomalyReadingCorrectionForm(forms.Form):
    expected = forms.DecimalField(max_digits=12, decimal_places=3, localize=True)
    value = forms.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal(0), localize=True)
    reason = forms.CharField(max_length=1000)


class ConsumerCreateForm(forms.ModelForm):
    new_username = forms.CharField(
        label="Новый логин",
        required=False,
        help_text="Заполните вместе с паролем, если учётная запись ещё не создана.",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    new_password = forms.CharField(
        label="Пароль нового пользователя",
        required=False,
        widget=forms.PasswordInput(attrs={"class": "form-control"}, render_value=True),
    )

    class Meta:
        model = Consumer
        fields = [
            "user",
            "account_number",
            "full_name",
            "address",
            "phone",
            "contract_number",
            "tariff_rate",
            "is_active",
        ]
        labels = {
            "user": "Учётная запись потребителя",
            "account_number": "Лицевой счёт",
            "full_name": "ФИО",
            "address": "Адрес",
            "phone": "Контактный телефон",
            "contract_number": "Номер договора",
            "tariff_rate": "Тариф, ₽/кВт·ч",
            "is_active": "Активен",
        }
        widgets = {
            "user": forms.Select(attrs={"class": "form-select"}),
            "account_number": forms.TextInput(attrs={"class": "form-control"}),
            "full_name": forms.TextInput(attrs={"class": "form-control"}),
            "address": forms.TextInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "placeholder": "+7 927 123-45-67"}),
            "contract_number": forms.TextInput(attrs={"class": "form-control"}),
            "tariff_rate": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        assigned_ids = Consumer.objects.exclude(user__isnull=True).values_list("user_id", flat=True)
        users = User.objects.filter(role=User.Role.CONSUMER)
        if self.instance and self.instance.pk and self.instance.user_id:
            users = users.exclude(pk__in=assigned_ids).union(User.objects.filter(pk=self.instance.user_id))
        else:
            users = users.exclude(pk__in=assigned_ids)
        self.fields["user"].queryset = users.order_by("username")
        self.fields["user"].required = False
        self.fields["user"].label = "Существующая учётная запись"
        if self.instance and self.instance.pk:
            self.fields.pop("new_username", None)
            self.fields.pop("new_password", None)
        else:
            self.order_fields([
                "user",
                "new_username",
                "new_password",
                "account_number",
                "full_name",
                "address",
                "phone",
                "contract_number",
                "tariff_rate",
                "is_active",
            ])

    def clean(self):
        cleaned = super().clean()
        if self.instance and self.instance.pk:
            return cleaned

        existing_user = cleaned.get("user")
        username = (cleaned.get("new_username") or "").strip()
        password = cleaned.get("new_password") or ""

        if existing_user and username:
            raise forms.ValidationError(
                "Выберите существующую учётную запись или создайте новую, но не оба варианта."
            )
        if bool(username) != bool(password):
            raise forms.ValidationError(
                "Для новой учётной записи необходимо указать и логин, и пароль."
            )
        if username and User.objects.filter(username=username).exists():
            self.add_error("new_username", "Пользователь с таким логином уже существует.")
        if password:
            try:
                validate_password(password)
            except ValidationError as error:
                self.add_error("new_password", error)
        return cleaned

    def create_requested_user(self):
        username = (self.cleaned_data.get("new_username") or "").strip()
        password = self.cleaned_data.get("new_password") or ""
        if not username:
            return None
        return User.objects.create_user(
            username=username,
            password=password,
            role=User.Role.CONSUMER,
        )

    def clean_user(self):
        user = self.cleaned_data.get("user")
        if user is not None and not user.is_consumer:
            raise forms.ValidationError("К потребителю можно привязать только учётную запись с ролью потребителя.")
        return user

    def clean_tariff_rate(self):
        value = self.cleaned_data["tariff_rate"]
        if value < Decimal("0.00"):
            raise forms.ValidationError("Тариф не может быть отрицательным.")
        return value


class MeterReadingForm(forms.Form):
    meter = forms.ModelChoiceField(
        queryset=Meter.objects.none(),
        required=False,
        label="Прибор учёта",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    reading_date = forms.DateField(
        label="Дата показания",
        widget=forms.DateInput(attrs=date_input_attrs(allow_future=False))
    )
    value = forms.DecimalField(
        label="Показание, кВт·ч",
        min_value=Decimal("0.00"),
        max_digits=12,
        decimal_places=3,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
    )

    def __init__(self, *args, meters=None, **kwargs):
        super().__init__(*args, **kwargs)
        if meters is not None:
            self.fields["meter"].queryset = meters


class PhotoReadingForm(forms.Form):
    meter = forms.ModelChoiceField(
        queryset=Meter.objects.none(),
        label="Прибор учёта",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    reading_date = forms.DateField(
        label="Дата показания",
        widget=forms.DateInput(attrs=date_input_attrs(allow_future=False)),
    )
    photo = MeterPhotoField()

    def __init__(self, *args, meters=None, **kwargs):
        super().__init__(*args, **kwargs)
        if meters is not None:
            self.fields["meter"].queryset = meters

    def clean(self):
        cleaned = super().clean()
        reading_date = cleaned.get("reading_date")
        if reading_date is not None:
            try:
                validate_reading_date(reading_date, cleaned.get("meter"))
            except ValidationError as error:
                self.add_error("reading_date", error)
        return cleaned


class SupplyObjectForm(forms.ModelForm):
    class Meta:
        model = SupplyObject
        fields = ["consumer", "address", "network_object", "object_type", "area_m2", "residents_count", "status"]
        labels = {
            "consumer": "Потребитель",
            "address": "Адрес",
            "object_type": "Тип объекта",
            "area_m2": "Площадь, м²",
            "residents_count": "Количество проживающих",
            "status": "Статус",
        }
        widgets = {
            "consumer": forms.Select(attrs={"class": "form-select"}),
            "address": forms.TextInput(attrs={"class": "form-control"}),
            "object_type": forms.TextInput(attrs={"class": "form-control"}),
            "area_m2": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "residents_count": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "status": forms.Select(attrs={"class": "form-select"}),
        }


class ContractForm(forms.ModelForm):
    class Meta:
        model = Contract
        fields = ["consumer", "supply_object", "number", "start_date", "end_date", "status"]
        labels = {
            "consumer": "Потребитель",
            "supply_object": "Объект потребления",
            "number": "Номер договора",
            "start_date": "Дата начала",
            "end_date": "Дата окончания",
            "status": "Статус",
        }
        widgets = {
            "consumer": forms.Select(attrs={"class": "form-select"}),
            "supply_object": forms.Select(attrs={"class": "form-select"}),
            "number": forms.TextInput(attrs={"class": "form-control"}),
            "start_date": forms.DateInput(attrs=date_input_attrs(), format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs=date_input_attrs(), format="%Y-%m-%d"),
            "status": forms.Select(attrs={"class": "form-select"}),
        }

    def clean(self):
        cleaned_data = super().clean()
        consumer = cleaned_data.get("consumer")
        supply_object = cleaned_data.get("supply_object")
        if consumer and supply_object and supply_object.consumer_id != consumer.id:
            raise forms.ValidationError(
                "Объект потребления должен принадлежать выбранному потребителю."
            )
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if start_date:
            validate_business_date(start_date)
        if end_date:
            validate_business_date(end_date)
        if start_date and end_date and end_date < start_date:
            raise forms.ValidationError("Дата окончания договора не может быть раньше начала.")
        return cleaned_data


class MeterForm(forms.ModelForm):
    class Meta:
        model = Meter
        fields = [
            "supply_object",
            "serial_number",
            "model_name",
            "meter_type",
            "install_date",
            "commissioning_reading",
            "multiplier",
            "phase_count",
            "status",
            "replaced_by",
            "replacement_date",
        ]
        labels = {
            "supply_object": "Объект потребления",
            "serial_number": "Серийный номер",
            "model_name": "Модель",
            "meter_type": "Тип прибора",
            "install_date": "Дата установки",
            "commissioning_reading": "Начальное показание, кВт·ч",
            "multiplier": "Коэффициент",
            "phase_count": "Количество фаз",
            "status": "Статус",
            "replaced_by": "Заменён на прибор",
        }
        widgets = {
            "supply_object": forms.Select(attrs={"class": "form-select"}),
            "serial_number": forms.TextInput(attrs={"class": "form-control"}),
            "model_name": forms.TextInput(attrs={"class": "form-control"}),
            "meter_type": forms.TextInput(attrs={"class": "form-control"}),
            "install_date": forms.DateInput(attrs=date_input_attrs(allow_future=False), format="%Y-%m-%d"),
            "commissioning_reading": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.001"}
            ),
            "multiplier": forms.NumberInput(attrs={"class": "form-control", "step": "0.001"}),
            "phase_count": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "status": forms.Select(attrs={"class": "form-select"}),
            "replaced_by": forms.Select(attrs={"class": "form-select"}),
            "replacement_date": forms.DateInput(attrs=date_input_attrs(allow_future=False), format="%Y-%m-%d"),
        }

    def clean_install_date(self):
        value = self.cleaned_data["install_date"]
        validate_not_future_date(value)
        return value

    def clean(self):
        cleaned = super().clean()
        replaced_by = cleaned.get("replaced_by")
        replacement_date = cleaned.get("replacement_date")
        installation = cleaned.get("install_date")
        if replacement_date:
            validate_not_future_date(replacement_date)
            if installation and replacement_date < installation:
                self.add_error("replacement_date", "Дата замены раньше установки прибора.")
        changed_replacement = (
            self.instance.pk is None or any(
                field in self.changed_data for field in ("status", "replaced_by", "replacement_date")
            )
        )
        if cleaned.get("status") == Meter.Status.REPLACED and changed_replacement:
            if not replaced_by:
                self.add_error("replaced_by", "Укажите новый прибор.")
            if not replacement_date:
                self.add_error("replacement_date", "Укажите дату замены.")
            if replaced_by and "replaced_by" in self.changed_data and replaced_by.status != Meter.Status.ACTIVE:
                self.add_error("replaced_by", "Для новой замены выберите действующий прибор.")
        elif replaced_by or replacement_date:
            if cleaned.get("status") != Meter.Status.REPLACED:
                self.add_error("status", "Для сохранения сведений о замене выберите статус «Заменен».")
        if (self.instance.pk and "supply_object" in self.changed_data
                and (self.instance.readings.exists() or self.instance.replaced_meters.exists()
                     or self.instance.replaced_by_id)):
            self.add_error("supply_object", "Прибор с историей должен оставаться по исходному адресу.")
        return cleaned

    def clean_multiplier(self):
        value = self.cleaned_data["multiplier"]
        if value <= 0:
            raise forms.ValidationError("Коэффициент прибора должен быть больше нуля.")
        return value
