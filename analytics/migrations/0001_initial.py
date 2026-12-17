from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="EnergyBalance",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("period_start", models.DateField()),
                ("period_end", models.DateField()),
                ("supplied_kwh", models.DecimalField(decimal_places=3, max_digits=16)),
                ("consumed_kwh", models.DecimalField(decimal_places=3, max_digits=16)),
                ("losses_kwh", models.DecimalField(decimal_places=3, max_digits=16)),
                ("loss_percent", models.DecimalField(decimal_places=3, default=Decimal("0.000"), max_digits=8)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "verbose_name": "Энергобаланс",
                "verbose_name_plural": "Энергобалансы",
                "ordering": ["-period_end", "-created_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="energybalance",
            constraint=models.UniqueConstraint(fields=("period_start", "period_end"), name="unique_energy_balance_period"),
        ),
    ]
