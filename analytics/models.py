from __future__ import annotations

from decimal import Decimal

from django.db import models


class EnergyBalance(models.Model):
    period_start = models.DateField()
    period_end = models.DateField()
    supplied_kwh = models.DecimalField(max_digits=16, decimal_places=3)
    consumed_kwh = models.DecimalField(max_digits=16, decimal_places=3)
    losses_kwh = models.DecimalField(max_digits=16, decimal_places=3)
    loss_percent = models.DecimalField(max_digits=8, decimal_places=3, default=Decimal("0.000"))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period_end", "-created_at"]
        verbose_name = "Энергобаланс"
        verbose_name_plural = "Энергобалансы"
        constraints = [
            models.UniqueConstraint(
                fields=["period_start", "period_end"],
                name="unique_energy_balance_period",
            )
        ]

    def __str__(self) -> str:
        return f"{self.period_start} — {self.period_end}: потери {self.losses_kwh} кВт·ч"
