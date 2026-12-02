from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.models import Sum

from billing.models import Invoice, Payment
from consumers.models import Consumer, Meter

from .models import EnergyBalance


def get_dashboard_summary() -> dict[str, Decimal | int]:
    consumers = Consumer.objects.filter(is_active=True).count()
    total_billed = Invoice.objects.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    total_paid = (
        Payment.objects.filter(status=Payment.Status.SUCCESS).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    overdue = Invoice.objects.filter(status=Invoice.Status.OVERDUE).count()
    collection_rate = (
        (total_paid / total_billed * Decimal("100")).quantize(Decimal("0.01"))
        if total_billed > 0
        else Decimal("0.00")
    )
    return {
        "consumers": consumers,
        "total_billed": total_billed,
        "total_paid": total_paid,
        "overdue": overdue,
        "collection_rate": collection_rate,
    }


def get_consumption_report(*, date_from: date, date_to: date) -> dict[str, object]:
    from_period = date_from.strftime("%Y-%m")
    to_period = date_to.strftime("%Y-%m")
    invoices = (
        Invoice.objects.select_related("consumer", "contract")
        .filter(billing_period__gte=from_period, billing_period__lte=to_period)
        .order_by("billing_period", "consumer__full_name")
    )
    total = invoices.aggregate(total=Sum("consumption_kwh"))["total"] or Decimal("0.000")
    return {"rows": invoices, "total_consumption": total}


def get_payment_report(*, date_from: date, date_to: date) -> dict[str, Decimal]:
    from_period = date_from.strftime("%Y-%m")
    to_period = date_to.strftime("%Y-%m")
    invoices = Invoice.objects.filter(
        billing_period__gte=from_period,
        billing_period__lte=to_period,
    )
    billed = invoices.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    paid = (
        Payment.objects.filter(
            invoice__in=invoices,
            status=Payment.Status.SUCCESS,
        ).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    rate = (
        (paid / billed * Decimal("100")).quantize(Decimal("0.01"))
        if billed > 0
        else Decimal("0.00")
    )
    return {"billed": billed, "paid": paid, "collection_rate": rate}


def calculate_consumption_from_meters(*, date_from: date, date_to: date) -> Decimal:
    total = Decimal("0.000")
    for meter in Meter.objects.filter(status=Meter.Status.ACTIVE):
        readings = meter.readings.filter(status="CONFIRMED").order_by("reading_date", "created_at")
        previous = readings.filter(reading_date__lte=date_from).last()
        current = readings.filter(reading_date__gt=date_from, reading_date__lte=date_to).last()
        if previous is None or current is None or current.value < previous.value:
            continue
        total += (current.value - previous.value) * meter.multiplier
    return total.quantize(Decimal("0.001"))


def create_energy_balance(*, date_from: date, date_to: date, supplied_kwh: Decimal) -> EnergyBalance:
    consumed = calculate_consumption_from_meters(date_from=date_from, date_to=date_to)
    losses = (supplied_kwh - consumed).quantize(Decimal("0.001"))
    loss_percent = (
        (losses / supplied_kwh * Decimal("100")).quantize(Decimal("0.001"))
        if supplied_kwh > 0
        else Decimal("0.000")
    )
    balance, _created = EnergyBalance.objects.update_or_create(
        period_start=date_from,
        period_end=date_to,
        defaults={
            "supplied_kwh": supplied_kwh,
            "consumed_kwh": consumed,
            "losses_kwh": losses,
            "loss_percent": loss_percent,
        },
    )
    return balance
