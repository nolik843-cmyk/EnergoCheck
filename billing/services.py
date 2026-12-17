from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from consumers.models import Consumer, Contract
from notifications.models import Notification

from .models import Invoice, Payment, Tariff


@transaction.atomic
def create_invoice_for_consumer(
    consumer: Consumer,
    billing_period: str,
    previous_reading: Decimal,
    current_reading: Decimal,
    due_date: date,
    tariff_rate: Decimal | None = None,
    contract: Contract | None = None,
) -> Invoice:
    Consumer.objects.select_for_update().get(pk=consumer.pk)
    if current_reading < previous_reading:
        raise ValidationError("Текущее показание не может быть меньше предыдущего.")
    if contract:
        if contract.consumer_id != consumer.pk:
            raise ValidationError("Договор относится к другому потребителю.")
        if Invoice.objects.filter(contract=contract, billing_period=billing_period).exists():
            raise ValidationError("Счёт по этому договору за указанный период уже выставлен.")
    rate = tariff_rate or consumer.tariff_rate
    if rate < Decimal("0.00"):
        raise ValidationError("Тариф не может быть отрицательным.")
    consumption = current_reading - previous_reading
    invoice = Invoice.objects.create(
        consumer=consumer,
        contract=contract,
        billing_period=billing_period,
        previous_reading=previous_reading,
        current_reading=current_reading,
        consumption_kwh=consumption,
        tariff_rate=rate,
        total_amount=(consumption * rate).quantize(Decimal("0.01")),
        due_date=due_date,
        status=Invoice.Status.ISSUED,
    )
    return invoice


def get_tariff_for_date(target_date: date) -> Tariff:
    tariff = (
        Tariff.objects.filter(
            valid_from__lte=target_date,
            is_active=True,
        )
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=target_date))
        .order_by("-valid_from", "-pk")
        .first()
    )
    if tariff is None:
        raise ValidationError("Для выбранной даты не найден действующий тариф.")
    return tariff


@transaction.atomic
def generate_invoice(
    *,
    contract: Contract,
    period_start: date,
    period_end: date,
    due_date: date,
    tariff: Tariff | None = None,
) -> Invoice:
    if period_end < period_start:
        raise ValidationError("Конец расчётного периода не может быть раньше начала.")
    if due_date < period_end:
        raise ValidationError("Срок оплаты не может быть раньше конца расчётного периода.")

    Consumer.objects.select_for_update().get(pk=contract.consumer_id)
    billing_period = period_end.strftime("%Y-%m")
    existing = Invoice.objects.filter(contract=contract, billing_period=billing_period).first()
    if existing is not None:
        return existing

    meters = contract.supply_object.meters.filter(status="ACTIVE").order_by("pk")
    meter_count = meters.count()
    if meter_count == 0:
        raise ValidationError("Для объекта договора не найден действующий прибор учёта.")
    if meter_count > 1:
        raise ValidationError(
            "Для объекта договора найдено несколько активных приборов учёта; "
            "сначала укажите единственный расчётный прибор."
        )
    meter = meters.first()

    readings = meter.readings.filter(status="CONFIRMED").order_by("reading_date", "created_at")
    previous_reading = readings.filter(reading_date__lte=period_start).last()
    current_reading = readings.filter(
        reading_date__gt=period_start,
        reading_date__lte=period_end,
    ).last()
    if previous_reading is None or current_reading is None:
        raise ValidationError(
            "Недостаточно подтверждённых показаний для расчёта: нужны показания на начало и конец периода."
        )
    if current_reading.value < previous_reading.value:
        raise ValidationError("Конечное показание меньше начального; требуется проверка показаний.")

    selected_tariff = tariff or get_tariff_for_date(period_end)
    consumption = (current_reading.value - previous_reading.value) * meter.multiplier
    return Invoice.objects.create(
        consumer=contract.consumer,
        contract=contract,
        billing_period=billing_period,
        previous_reading=previous_reading.value,
        current_reading=current_reading.value,
        consumption_kwh=consumption,
        tariff_rate=selected_tariff.price_per_kwh,
        tariff_name_snapshot=selected_tariff.name,
        price_per_kwh_snapshot=selected_tariff.price_per_kwh,
        total_amount=(consumption * selected_tariff.price_per_kwh).quantize(Decimal("0.01")),
        due_date=due_date,
        status=Invoice.Status.ISSUED,
    )


def get_invoice_balance(invoice: Invoice) -> Decimal:
    paid = invoice.payments.filter(status=Payment.Status.SUCCESS).aggregate(total=Sum("amount"))["total"]
    return (invoice.total_amount - (paid or Decimal("0.00"))).quantize(Decimal("0.01"))


def get_reconciliation_summary(*, consumer: Consumer, date_from: date, date_to: date) -> dict[str, Decimal]:
    invoices = consumer.invoices.filter(issued_at__date__gte=date_from, issued_at__date__lte=date_to)
    payments = Payment.objects.filter(
        invoice__consumer=consumer,
        status=Payment.Status.SUCCESS,
        paid_at__date__gte=date_from,
        paid_at__date__lte=date_to,
    )
    billed = invoices.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    paid = payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    return {
        "billed": billed,
        "paid": paid,
        "balance": (billed - paid).quantize(Decimal("0.01")),
    }


def register_payment(invoice: Invoice, amount: Decimal, method: str, reference: str) -> Payment:
    if amount <= Decimal("0.00"):
        raise ValidationError("Сумма оплаты должна быть больше нуля.")
    payment = Payment.objects.create(
        invoice=invoice,
        amount=amount,
        payment_method=method,
        reference=reference,
    )

    total_paid = sum(
        (
            item.amount
            for item in invoice.payments.filter(status=Payment.Status.SUCCESS)
        ),
        Decimal("0.00"),
    )
    if total_paid >= invoice.total_amount:
        invoice.status = Invoice.Status.PAID
        invoice.paid_at = timezone.now()
        invoice.save(update_fields=["status", "paid_at"])
    elif total_paid > Decimal("0.00"):
        invoice.status = Invoice.Status.PARTIALLY_PAID
        invoice.save(update_fields=["status"])

    _notify_consumer_about_payment(payment)
    return payment


@transaction.atomic
def register_demo_payment(*, invoice_id: int, amount: Decimal, user) -> Payment:
    locked_invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    paid_amount = sum(
        payment.amount for payment in locked_invoice.payments.filter(status=Payment.Status.SUCCESS)
    )
    remaining = (locked_invoice.total_amount - paid_amount).quantize(Decimal("0.01"))
    if remaining <= Decimal("0.00") or locked_invoice.status == Invoice.Status.PAID:
        raise ValidationError("Счет уже оплачен.")
    if amount <= Decimal("0.00"):
        raise ValidationError("Сумма оплаты должна быть больше нуля.")
    if amount > remaining:
        raise ValidationError("Сумма оплаты не может превышать остаток задолженности.")

    reference = f"DEMO-{locked_invoice.pk}-{timezone.now().strftime('%Y%m%d%H%M%S%f')}"
    payment = Payment.objects.create(
        invoice=locked_invoice,
        amount=amount,
        status=Payment.Status.SUCCESS,
        payment_method=Payment.Method.DEMO,
        reference=reference,
        demo_reference=reference,
        created_by=user,
    )
    new_total = paid_amount + amount
    locked_invoice.status = (
        Invoice.Status.PAID
        if new_total >= locked_invoice.total_amount
        else Invoice.Status.PARTIALLY_PAID
    )
    if locked_invoice.status == Invoice.Status.PAID:
        locked_invoice.paid_at = timezone.now()
    locked_invoice.save(update_fields=["status", "paid_at"])
    _notify_consumer_about_payment(payment)
    return payment


def _notify_consumer_about_payment(payment: Payment) -> None:
    """Show the consumer exactly which account and invoice received the payment."""
    consumer = payment.invoice.consumer
    if consumer.user_id is None:
        return
    status = "полностью оплачен" if payment.invoice.status == Invoice.Status.PAID else "оплачен частично"
    contract_number = payment.invoice.contract.number if payment.invoice.contract_id else consumer.contract_number
    Notification.objects.create(
        user=consumer.user,
        title="Платёж обработан",
        message=(
            f"Платёж {payment.amount} ₽ по счёту №{payment.invoice.pk} успешно зачислен. "
            f"Лицевой счёт: {consumer.account_number}. Договор: {contract_number}. "
            f"Период: {payment.invoice.billing_period}. Счёт {status}."
        ),
        notification_type=Notification.Type.SUCCESS,
    )
