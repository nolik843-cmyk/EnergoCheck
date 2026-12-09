# Generated manually for the educational EnergoCheck project.
from decimal import Decimal

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("consumers", "0004_consumptionanomaly"),
    ]

    operations = [
        migrations.CreateModel(
            name="NetworkObject",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=160)),
                ("address", models.CharField(max_length=255)),
                ("object_type", models.CharField(default="Объект распределительной сети", max_length=100)),
                ("status", models.CharField(choices=[("ACTIVE", "В эксплуатации"), ("OUTAGE", "Отключён"), ("REPAIR", "На ремонте")], default="ACTIVE", max_length=20)),
            ],
            options={"verbose_name": "Объект сети", "verbose_name_plural": "Объекты сети", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="ConnectionApplication",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("applicant_name", models.CharField(max_length=200)),
                ("address", models.CharField(max_length=255)),
                ("requested_power_kw", models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("estimated_cost", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12)),
                ("status", models.CharField(choices=[("NEW", "Новая"), ("REVIEWING", "На рассмотрении"), ("APPROVED", "Одобрена"), ("REJECTED", "Отклонена"), ("COMPLETED", "Подключение выполнено")], default="NEW", max_length=20)),
                ("notes", models.TextField(blank=True)),
                ("decision_comment", models.TextField(blank=True)),
                ("technical_conditions", models.TextField(blank=True)),
                ("submitted_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("consumer", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="connection_applications", to="consumers.consumer")),
            ],
            options={"verbose_name": "Заявка на технологическое присоединение", "verbose_name_plural": "Заявки на технологическое присоединение", "ordering": ["-submitted_at"]},
        ),
        migrations.CreateModel(
            name="Repair",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=180)),
                ("description", models.TextField(blank=True)),
                ("planned_start", models.DateField()),
                ("planned_end", models.DateField()),
                ("priority", models.CharField(choices=[("LOW", "Низкий"), ("NORMAL", "Обычный"), ("HIGH", "Высокий"), ("EMERGENCY", "Аварийный")], default="NORMAL", max_length=20)),
                ("status", models.CharField(choices=[("PLANNED", "Запланирован"), ("IN_PROGRESS", "Выполняется"), ("COMPLETED", "Завершён"), ("CANCELLED", "Отменён")], default="PLANNED", max_length=20)),
                ("responsible", models.CharField(blank=True, max_length=160)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("network_object", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="repairs", to="operations.networkobject")),
            ],
            options={"verbose_name": "Ремонт", "verbose_name_plural": "Ремонты", "ordering": ["status", "planned_start", "-priority"]},
        ),
    ]
