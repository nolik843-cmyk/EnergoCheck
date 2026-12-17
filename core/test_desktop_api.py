import json
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from consumers.models import Consumer, Meter, MeterReading, SupplyObject

User = get_user_model()


@pytest.fixture
def desktop_consumer(db):
    user = User.objects.create_user(
        username="desktop_consumer",
        password="StrongPass123!",
        role=User.Role.CONSUMER,
    )
    consumer = Consumer.objects.create(
        user=user,
        account_number="DESKTOP-A1",
        full_name="Desktop Потребитель",
        address="ул. Тестовая, 1",
        contract_number="DESKTOP-C1",
        tariff_rate=Decimal("5.00"),
    )
    supply_object = SupplyObject.objects.create(
        consumer=consumer,
        address=consumer.address,
    )
    meter = Meter.objects.create(
        supply_object=supply_object,
        serial_number="DESKTOP-M1",
        model_name="Тестовый счётчик",
        install_date=date(2026, 1, 1),
    )
    MeterReading.objects.create(
        consumer=consumer,
        meter=meter,
        reading_date=date(2026, 1, 25),
        value=Decimal("100.000"),
        status=MeterReading.Status.CONFIRMED,
    )
    return user, consumer, meter


@pytest.mark.django_db
def test_desktop_api_login_and_dashboard(client, desktop_consumer):
    response = client.post(
        reverse("desktop_login"),
        data=json.dumps(
            {"username": "desktop_consumer", "password": "StrongPass123!"}
        ),
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.json()["role"] == User.Role.CONSUMER

    response = client.get(reverse("desktop_dashboard"))
    assert response.status_code == 200
    payload = response.json()
    assert payload["consumer"]["account_number"] == "DESKTOP-A1"
    assert payload["meters"][0]["serial_number"] == "DESKTOP-M1"


@pytest.mark.django_db
def test_desktop_api_submits_reading_to_shared_database(client, desktop_consumer):
    _, consumer, meter = desktop_consumer
    client.post(
        reverse("desktop_login"),
        data=json.dumps(
            {"username": "desktop_consumer", "password": "StrongPass123!"}
        ),
        content_type="application/json",
    )

    response = client.post(
        reverse("desktop_submit_reading"),
        data=json.dumps(
            {
                "meter_id": meter.pk,
                "reading_date": "2026-02-25",
                "value": "90.000",
            }
        ),
        content_type="application/json",
    )

    assert response.status_code == 201
    reading = MeterReading.objects.get(
        consumer=consumer,
        meter=meter,
        reading_date=date(2026, 2, 25),
    )
    assert reading.value == Decimal("90.000")
    assert reading.status == MeterReading.Status.PENDING_REVIEW
