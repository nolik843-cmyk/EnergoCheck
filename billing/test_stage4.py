from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.urls import reverse

from billing.models import Invoice, Payment, Tariff
from billing.services import (
    create_invoice_for_consumer,
    generate_invoice,
    get_invoice_balance,
    get_reconciliation_summary,
    get_tariff_for_date,
    register_demo_payment,
)
from consumers.models import Consumer, Contract, Meter, MeterReading, SupplyObject

User = get_user_model()


@pytest.fixture
def billing_data(db):
    user = User.objects.create_user(
        username="billing_consumer_stage4",
        password="StrongPass123!",
        role=User.Role.CONSUMER,
    )
    consumer = Consumer.objects.create(
        user=user,
        account_number="BILL-A",
        full_name="Потребитель расчётов",
        address="ул. Расчётная, 1",
        contract_number="BILL-C-LEGACY",
        tariff_rate=Decimal("5.00"),
    )
    obj = SupplyObject.objects.create(consumer=consumer, address=consumer.address)
    contract = Contract.objects.create(
        consumer=consumer,
        supply_object=obj,
        number="BILL-C",
        start_date=date(2026, 1, 1),
    )
    meter = Meter.objects.create(
        supply_object=obj,
        serial_number="BILL-M",
        install_date=date(2026, 1, 1),
        multiplier=Decimal("2.000"),
    )
    MeterReading.objects.create(
        consumer=consumer,
        meter=meter,
        reading_date=date(2026, 10, 1),
        value=Decimal("100.000"),
    )
    MeterReading.objects.create(
        consumer=consumer,
        meter=meter,
        reading_date=date(2026, 10, 31),
        value=Decimal("130.000"),
    )
    tariff = Tariff.objects.create(
        name="Октябрь 2026",
        price_per_kwh=Decimal("6.0000"),
        valid_from=date(2026, 10, 1),
        valid_to=date(2026, 10, 31),
    )
    return user, consumer, contract, meter, tariff


@pytest.mark.django_db
def test_tariff_selection_respects_period_and_latest_version():
    Tariff.objects.create(
        name="Старый", price_per_kwh=Decimal("4.0000"),
        valid_from=date(2026, 1, 1), valid_to=date(2026, 6, 30)
    )
    latest = Tariff.objects.create(
        name="Новый", price_per_kwh=Decimal("5.0000"),
        valid_from=date(2026, 7, 1)
    )
    assert get_tariff_for_date(date(2026, 8, 1)) == latest


@pytest.mark.django_db
def test_generate_invoice_uses_contract_meter_multiplier(billing_data):
    user, consumer, contract, meter, tariff = billing_data
    invoice = generate_invoice(
        contract=contract,
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        due_date=date(2026, 11, 15),
        tariff=tariff,
    )
    assert invoice.previous_reading == Decimal("100.000")
    assert invoice.current_reading == Decimal("130.000")
    assert invoice.consumption_kwh == Decimal("60.000")
    assert invoice.total_amount == Decimal("360.00")
    assert invoice.tariff_name_snapshot == tariff.name


@pytest.mark.django_db
def test_partial_payment_balance_and_reconciliation(billing_data):
    user, consumer, contract, meter, tariff = billing_data
    invoice = generate_invoice(
        contract=contract,
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        due_date=date(2026, 11, 15),
        tariff=tariff,
    )
    register_demo_payment(invoice_id=invoice.pk, amount=Decimal("100.00"), user=user)
    assert get_invoice_balance(invoice) == Decimal("260.00")
    summary = get_reconciliation_summary(
        consumer=consumer,
        date_from=date(2026, 1, 1),
        date_to=date(2026, 12, 31),
    )
    assert summary["billed"] == Decimal("360.00")
    assert summary["paid"] == Decimal("100.00")
    assert summary["balance"] == Decimal("260.00")


@pytest.mark.django_db
def test_consumer_can_open_own_invoice_pdf(client, billing_data):
    user, consumer, contract, meter, tariff = billing_data
    invoice = generate_invoice(
        contract=contract,
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        due_date=date(2026, 11, 15),
        tariff=tariff,
    )
    client.force_login(user)
    response = client.get(reverse("invoice_pdf", kwargs={"invoice_id": invoice.pk}))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


@pytest.mark.django_db
def test_other_consumer_cannot_open_invoice_pdf(client, billing_data):
    user, consumer, contract, meter, tariff = billing_data
    invoice = generate_invoice(
        contract=contract,
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        due_date=date(2026, 11, 15),
        tariff=tariff,
    )
    other = User.objects.create_user(
        username="billing_other", password="StrongPass123!", role=User.Role.CONSUMER
    )
    client.force_login(other)
    response = client.get(reverse("invoice_pdf", kwargs={"invoice_id": invoice.pk}))
    assert response.status_code == 404


@pytest.mark.django_db
def test_manual_invoice_rejects_decreasing_reading(billing_data):
    user, consumer, contract, meter, tariff = billing_data
    with pytest.raises(ValidationError, match="меньше предыдущего"):
        create_invoice_for_consumer(
            consumer=consumer,
            billing_period="2026-11",
            previous_reading=Decimal("200.000"),
            current_reading=Decimal("150.000"),
            due_date=date(2026, 12, 15),
        )


@pytest.mark.django_db
def test_generate_invoice_rejects_multiple_active_meters(billing_data):
    user, consumer, contract, meter, tariff = billing_data
    Meter.objects.create(
        supply_object=contract.supply_object,
        serial_number="BILL-M-SECOND",
        install_date=date(2026, 1, 1),
    )
    with pytest.raises(ValidationError, match="несколько активных приборов"):
        generate_invoice(
            contract=contract,
            period_start=date(2026, 10, 1),
            period_end=date(2026, 10, 31),
            due_date=date(2026, 11, 15),
            tariff=tariff,
        )
