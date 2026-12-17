from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from consumers.models import Consumer


class NetworkObject(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "В эксплуатации"
        OUTAGE = "OUTAGE", "Отключён"
        REPAIR = "REPAIR", "На ремонте"

    name = models.CharField(max_length=160)
    address = models.CharField(max_length=255)
    object_type = models.CharField(max_length=100, default="Объект распределительной сети")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["name"]
        verbose_name = "Объект сети"
        verbose_name_plural = "Объекты сети"

    def __str__(self) -> str:
        return self.name


class Repair(models.Model):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Запланирован"
        IN_PROGRESS = "IN_PROGRESS", "Выполняется"
        COMPLETED = "COMPLETED", "Завершён"
        CANCELLED = "CANCELLED", "Отменён"

    class Priority(models.TextChoices):
        LOW = "LOW", "Низкий"
        NORMAL = "NORMAL", "Обычный"
        HIGH = "HIGH", "Высокий"
        EMERGENCY = "EMERGENCY", "Аварийный"

    network_object = models.ForeignKey(
        NetworkObject, on_delete=models.PROTECT, related_name="repairs"
    )
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    planned_start = models.DateField()
    planned_end = models.DateField()
    priority = models.CharField(max_length=20, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    responsible = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["status", "planned_start", "-priority"]
        verbose_name = "Ремонт"
        verbose_name_plural = "Ремонты"

    def clean(self):
        super().clean()
        if self.planned_end and self.planned_start and self.planned_end < self.planned_start:
            raise ValidationError({"planned_end": "Дата окончания ремонта не может быть раньше начала."})

    def __str__(self) -> str:
        return f"{self.network_object}: {self.title}"


class ConnectionApplication(models.Model):
    class Status(models.TextChoices):
        NEW = "NEW", "Новая"
        REVIEWING = "REVIEWING", "На рассмотрении"
        APPROVED = "APPROVED", "Одобрена"
        REJECTED = "REJECTED", "Отклонена"
        COMPLETED = "COMPLETED", "Подключение выполнено"

    consumer = models.ForeignKey(
        Consumer, on_delete=models.CASCADE, related_name="connection_applications"
    )
    applicant_name = models.CharField(max_length=200)
    address = models.CharField(max_length=255)
    requested_power_kw = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    notes = models.TextField(blank=True)
    decision_comment = models.TextField(blank=True)
    technical_conditions = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-submitted_at"]
        verbose_name = "Заявка на технологическое присоединение"
        verbose_name_plural = "Заявки на технологическое присоединение"

    def __str__(self) -> str:
        return f"Заявка №{self.pk or 'новая'} — {self.applicant_name}"
