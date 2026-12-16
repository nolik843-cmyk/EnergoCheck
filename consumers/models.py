from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models


class Consumer(models.Model):
    class Meta:
        verbose_name = "Потребитель"
        verbose_name_plural = "Потребители"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="consumer_profile",
        blank=True,
        null=True,
    )
    account_number = models.CharField(max_length=30, unique=True)
    full_name = models.CharField(max_length=200)
    address = models.CharField(max_length=255)
    phone = models.CharField(max_length=32, blank=True)
    contract_number = models.CharField(max_length=50, unique=True)
    tariff_rate = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.full_name} ({self.account_number})"


class SupplyObject(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Активен"
        SUSPENDED = "SUSPENDED", "Приостановлен"
        CLOSED = "CLOSED", "Закрыт"

    consumer = models.ForeignKey(
        Consumer,
        on_delete=models.CASCADE,
        related_name="supply_objects",
    )
    address = models.CharField(max_length=255)
    network_object = models.ForeignKey(
        "operations.NetworkObject", on_delete=models.PROTECT, null=True, blank=True,
        related_name="supply_objects", verbose_name="Объект сети",
    )
    object_type = models.CharField(max_length=80, default="Жилой объект")
    area_m2 = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    residents_count = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["address"]
        verbose_name = "Объект потребления"
        verbose_name_plural = "Объекты потребления"

    def __str__(self) -> str:
        return f"{self.address} ({self.consumer.full_name})"


class Contract(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Действует"
        SUSPENDED = "SUSPENDED", "Приостановлен"
        CLOSED = "CLOSED", "Закрыт"

    consumer = models.ForeignKey(Consumer, on_delete=models.CASCADE, related_name="contracts")
    supply_object = models.ForeignKey(
        SupplyObject,
        on_delete=models.PROTECT,
        related_name="contracts",
    )
    number = models.CharField(max_length=50, unique=True)
    start_date = models.DateField()
    end_date = models.DateField(blank=True, null=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date", "number"]
        verbose_name = "Договор"
        verbose_name_plural = "Договоры"

    def clean(self):
        super().clean()
        if self.supply_object_id and self.consumer_id:
            if self.supply_object.consumer_id != self.consumer_id:
                raise ValidationError({"supply_object": "Объект принадлежит другому потребителю."})
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Дата завершения раньше даты начала договора."})

    def __str__(self) -> str:
        return self.number


class Meter(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Активен"
        REPLACED = "REPLACED", "Заменен"
        RETIRED = "RETIRED", "Выведен из эксплуатации"

    supply_object = models.ForeignKey(SupplyObject, on_delete=models.CASCADE, related_name="meters")
    serial_number = models.CharField(max_length=80, unique=True)
    model_name = models.CharField(max_length=120, blank=True)
    meter_type = models.CharField(max_length=80, default="Электросчетчик")
    install_date = models.DateField()
    commissioning_reading = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    multiplier = models.DecimalField(max_digits=8, decimal_places=3, default=Decimal("1.000"))
    phase_count = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    replaced_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="replaced_meters",
    )
    replacement_date = models.DateField(null=True, blank=True, verbose_name="Дата замены")

    class Meta:
        ordering = ["serial_number"]
        verbose_name = "Прибор учета"
        verbose_name_plural = "Приборы учета"

    def clean(self):
        super().clean()
        if self.multiplier is not None and self.multiplier <= 0:
            raise ValidationError({"multiplier": "Коэффициент прибора должен быть больше нуля."})
        if self.replaced_by_id and self.replaced_by_id == self.pk:
            raise ValidationError({"replaced_by": "Прибор нельзя заменить самим собой."})
        if self.replaced_by_id and self.supply_object_id:
            if self.replaced_by.supply_object_id != self.supply_object_id:
                raise ValidationError({"replaced_by": "Новый прибор должен относиться к тому же объекту."})

    def __str__(self) -> str:
        return self.serial_number


class MeterReading(models.Model):
    class Source(models.TextChoices):
        MANUAL = "MANUAL", "Вручную"
        PHOTO = "PHOTO", "Фотография"
        CAMERA = "CAMERA", "Камера"
        EMPLOYEE = "EMPLOYEE", "Сотрудник"

    class Status(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Подтверждено"
        PENDING_REVIEW = "PENDING_REVIEW", "Ожидает проверки"
        REJECTED = "REJECTED", "Отклонено"

    class Meta:
        verbose_name = "Показание"
        verbose_name_plural = "Показания"
        ordering = ["-reading_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["consumer", "meter", "reading_date", "value"],
                condition=models.Q(meter__isnull=False, status="CONFIRMED"),
                name="unique_confirmed_reading_for_meter",
            ),
        ]

    consumer = models.ForeignKey(
        Consumer,
        on_delete=models.CASCADE,
        related_name="meter_readings",
    )
    meter = models.ForeignKey(
        Meter,
        on_delete=models.SET_NULL,
        related_name="readings",
        blank=True,
        null=True,
    )
    reading_date = models.DateField()
    value = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUAL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CONFIRMED)
    photo = models.ImageField(upload_to="meter-readings/%Y/%m/", blank=True, null=True)
    photo_checksum = models.CharField(max_length=64, blank=True, null=True, unique=True)
    photo_filename = models.CharField(max_length=255, blank=True)
    recognized_value = models.DecimalField(max_digits=12, decimal_places=3, blank=True, null=True)
    recognition_confidence = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        blank=True,
        null=True,
    )
    recognition_segment_quality = models.DecimalField(max_digits=5, decimal_places=4, blank=True, null=True)
    review_comment = models.TextField(blank=True)
    confirmed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def recognition_confidence_percent(self):
        confidence = self.recognition_confidence
        return confidence * 100 if self.recognized_value is not None and confidence is not None else None

    @property
    def segment_quality_percent(self):
        quality = self.recognition_segment_quality
        return quality * 100 if quality is not None else None

    def __str__(self) -> str:
        return f"{self.consumer.full_name} - {self.value} ({self.reading_date})"


class ConsumptionAnomaly(models.Model):
    class InvestigationResult(models.TextChoices):
        UNDETERMINED = "UNDETERMINED", "Причина не установлена"
        READING_ERROR = "READING_ERROR", "Ошибка показания"
        EXPLAINED = "EXPLAINED", "Расход объяснён"
        FURTHER_REVIEW = "FURTHER_REVIEW", "Требуется дополнительная проверка"
        EVIDENCE_CONFIRMED = "EVIDENCE_CONFIRMED", "Неучтённый расход подтверждён"

    class Status(models.TextChoices):
        NEW = "NEW", "Новое"
        REVIEWING = "REVIEWING", "На проверке"
        CONFIRMED = "CONFIRMED", "Подтверждено"
        REJECTED = "REJECTED", "Отклонено"

    consumer = models.ForeignKey(
        Consumer,
        on_delete=models.CASCADE,
        related_name="consumption_anomalies",
    )
    meter = models.ForeignKey(
        Meter,
        on_delete=models.SET_NULL,
        related_name="consumption_anomalies",
        blank=True,
        null=True,
    )
    reading = models.ForeignKey(
        MeterReading,
        on_delete=models.SET_NULL,
        related_name="anomalies",
        blank=True,
        null=True,
    )
    period = models.DateField()
    anomaly_score = models.DecimalField(max_digits=8, decimal_places=5)
    anomaly_type = models.CharField(max_length=80, default="CONSUMPTION")
    description = models.TextField()
    model_version = models.CharField(max_length=40)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    detected_at = models.DateTimeField(auto_now_add=True)
    review_comment = models.TextField(blank=True)
    investigation_result = models.CharField(
        max_length=24, choices=InvestigationResult.choices, blank=True, default="",
    )

    class Meta:
        ordering = ["-detected_at"]
        verbose_name = "Аномалия потребления"
        verbose_name_plural = "Аномалии потребления"

    def __str__(self) -> str:
        return f"{self.consumer.full_name} / {self.period} / {self.anomaly_score}"


class ReadingCorrection(models.Model):
    anomaly = models.ForeignKey(ConsumptionAnomaly, on_delete=models.CASCADE, related_name="corrections")
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    previous_value = models.DecimalField(max_digits=12, decimal_places=3)
    corrected_value = models.DecimalField(max_digits=12, decimal_places=3)
    reason = models.TextField()
    ml_rechecked = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)
