from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from analytics.models import EnergyBalance
from analytics.services import create_energy_balance, get_dashboard_summary, get_payment_report
from billing.models import Invoice, Payment
from consumers.models import Consumer, Meter, MeterReading, SupplyObject

User = get_user_model()


@pytest.fixture
def analytics_data(db):
    employee = User.objects.create_user(
        username="analytics_stage6_employee",
        password="StrongPass123!",
        role=User.Role.EMPLOYEE,
    )
    consumer = Consumer.objects.create(
        account_number="ANL-A",
        full_name="Аналитический потребитель",
        address="ул. Отчётная, 1",
        contract_number="ANL-C",
        tariff_rate=Decimal("5.00"),
    )
    obj = SupplyObject.objects.create(consumer=consumer, address=consumer.address)
    meter = Meter.objects.create(
        supply_object=obj,
        serial_number="ANL-M",
        install_date=date(2026, 1, 1),
    )
    MeterReading.objects.create(
        consumer=consumer, meter=meter, reading_date=date(2026, 10, 1), value=Decimal("100")
    )
    MeterReading.objects.create(
        consumer=consumer, meter=meter, reading_date=date(2026, 10, 31), value=Decimal("180")
    )
    invoice = Invoice.objects.create(
        consumer=consumer,
        billing_period="2026-10",
        previous_reading=Decimal("100"),
        current_reading=Decimal("180"),
        consumption_kwh=Decimal("80"),
        tariff_rate=Decimal("5"),
        total_amount=Decimal("400"),
        due_date=date(2026, 11, 15),
    )
    Payment.objects.create(
        invoice=invoice,
        amount=Decimal("300"),
        reference="ANL-SUCCESS",
        status=Payment.Status.SUCCESS,
    )
    Payment.objects.create(
        invoice=invoice,
        amount=Decimal("50"),
        reference="ANL-FAILED",
        status=Payment.Status.FAILED,
    )
    return employee, consumer, meter, invoice


@pytest.mark.django_db
def test_dashboard_counts_only_successful_payments(analytics_data):
    employee, consumer, meter, invoice = analytics_data
    summary = get_dashboard_summary()
    assert summary["total_billed"] == Decimal("400")
    assert summary["total_paid"] == Decimal("300")
    assert summary["collection_rate"] == Decimal("75.00")


@pytest.mark.django_db
def test_energy_balance_calculates_losses_from_meter_readings(analytics_data):
    employee, consumer, meter, invoice = analytics_data
    balance = create_energy_balance(
        date_from=date(2026, 10, 1),
        date_to=date(2026, 10, 31),
        supplied_kwh=Decimal("100.000"),
    )
    assert balance.consumed_kwh == Decimal("80.000")
    assert balance.losses_kwh == Decimal("20.000")
    assert balance.loss_percent == Decimal("20.000")


@pytest.mark.django_db
def test_payment_report_ignores_failed_payments(analytics_data):
    employee, consumer, meter, invoice = analytics_data
    report = get_payment_report(date_from=date(2026, 10, 1), date_to=date(2026, 10, 31))
    assert report["billed"] == Decimal("400")
    assert report["paid"] == Decimal("300")
    assert report["collection_rate"] == Decimal("75.00")


@pytest.mark.django_db
def test_analytics_pages_require_employee(client, analytics_data):
    employee, consumer, meter, invoice = analytics_data
    consumer_user = User.objects.create_user(
        username="analytics_stage6_consumer",
        password="StrongPass123!",
        role=User.Role.CONSUMER,
    )
    client.force_login(consumer_user)
    assert client.get(reverse("analytics_dashboard")).status_code == 302

    client.force_login(employee)
    assert client.get(reverse("analytics_dashboard")).status_code == 200
    response = client.get(
        reverse("consumption_report"),
        {"date_from": "2026-10-01", "date_to": "2026-10-31"},
    )
    assert response.status_code == 200
    assert response.context["report"]["total_consumption"] == Decimal("80")


@pytest.mark.django_db
def test_consumption_csv_export(client, analytics_data):
    employee, consumer, meter, invoice = analytics_data
    client.force_login(employee)
    response = client.get(
        reverse("consumption_csv"),
        {"date_from": "2026-10-01", "date_to": "2026-10-31"},
    )
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    text = response.content.decode("utf-8-sig")
    assert "ANL-A" in text
    assert "80" in text


@pytest.mark.django_db
def test_energy_balance_includes_replaced_meter_history(analytics_data):
    employee, consumer, meter, invoice = analytics_data
    meter.status = Meter.Status.REPLACED
    meter.save(update_fields=["status"])
    balance = create_energy_balance(
        date_from=date(2026, 10, 1),
        date_to=date(2026, 10, 31),
        supplied_kwh=Decimal("100.000"),
    )
    assert balance.consumed_kwh == Decimal("80.000")


def test_employee_can_delete_only_selected_energy_balance(client, analytics_data):
    employee, consumer, meter, invoice = analytics_data
    balance = create_energy_balance(
        date_from=date(2026, 10, 1), date_to=date(2026, 10, 31), supplied_kwh=Decimal(100),
    )
    other = create_energy_balance(
        date_from=date(2026, 11, 1), date_to=date(2026, 11, 30), supplied_kwh=Decimal(100),
    )
    url = reverse("energy_balance_delete", args=[balance.pk])
    consumer_user = User.objects.create_user(username="delete_balance_consumer", role=User.Role.CONSUMER)
    client.force_login(consumer_user)
    assert client.post(url).status_code == 302
    assert EnergyBalance.objects.filter(pk=balance.pk).exists()

    client.force_login(employee)
    assert url in client.get(reverse("analytics_dashboard")).content.decode()
    confirmation = client.get(url)
    assert confirmation.status_code == 200
    assert "Удалить расчёт энергобаланса?" in confirmation.content.decode()
    assert EnergyBalance.objects.filter(pk=balance.pk).exists()

    response = client.post(url, follow=True)
    assert response.redirect_chain == [(reverse("analytics_dashboard"), 302)]
    assert "Расчёт энергобаланса удалён." in response.content.decode()
    assert list(EnergyBalance.objects.all()) == [other]
    assert meter.readings.count() == 2
    assert Invoice.objects.filter(pk=invoice.pk).exists()
