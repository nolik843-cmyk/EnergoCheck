from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from consumers.anomaly_services import (
    build_anomaly_features,
    build_training_features,
    detect_reading_anomaly,
)
from consumers.models import Consumer, ConsumptionAnomaly, Meter, MeterReading, SupplyObject
from integrations.ml.anomaly_detector import AnomalyPrediction

User = get_user_model()


class StubDetector:
    def __init__(self, is_anomaly: bool):
        self.is_anomaly = is_anomaly

    def predict(self, features):
        return AnomalyPrediction(
            is_anomaly=self.is_anomaly,
            score=Decimal("0.90000"),
            model_version="stub-v1",
            explanation="stub",
        )


@pytest.fixture
def meter_history(db):
    consumer = Consumer.objects.create(
        account_number="AN-A",
        full_name="Аномальный потребитель",
        address="ул. Аналитическая, 1",
        contract_number="AN-C",
        tariff_rate=Decimal("5.00"),
    )
    obj = SupplyObject.objects.create(consumer=consumer, address=consumer.address)
    meter = Meter.objects.create(
        supply_object=obj,
        serial_number="AN-M",
        install_date=date(2026, 1, 1),
    )
    readings = []
    for month, value in [(1, 100), (2, 120), (3, 141), (4, 161), (5, 182), (6, 202)]:
        readings.append(MeterReading.objects.create(
            consumer=consumer,
            meter=meter,
            reading_date=date(2026, month, 1),
            value=Decimal(value),
            status=MeterReading.Status.CONFIRMED,
        ))
    return consumer, meter, readings


@pytest.mark.django_db
def test_features_use_consumption_delta_not_absolute_reading(meter_history):
    consumer, meter, readings = meter_history
    features = build_anomaly_features(MeterReading.objects.filter(meter=meter))
    assert len(features) == 5
    assert features[0][0] == 20.0
    assert features[1][0] == 21.0
    assert features[0][5] in (28.0, 29.0, 31.0)


@pytest.mark.django_db
def test_training_features_do_not_mix_meters(meter_history):
    consumer, meter, readings = meter_history
    obj2 = SupplyObject.objects.create(consumer=consumer, address="ул. Аналитическая, 2")
    meter2 = Meter.objects.create(
        supply_object=obj2,
        serial_number="AN-M2",
        install_date=date(2026, 1, 1),
    )
    MeterReading.objects.create(
        consumer=consumer, meter=meter2,
        reading_date=date(2026, 1, 1), value=Decimal("1000"),
    )
    MeterReading.objects.create(
        consumer=consumer, meter=meter2,
        reading_date=date(2026, 2, 1), value=Decimal("1010"),
    )
    features = build_training_features(MeterReading.objects.all())
    consumption_values = [row[0] for row in features]
    assert 10.0 in consumption_values
    assert all(value < 100 for value in consumption_values)


@pytest.mark.django_db
def test_normal_prediction_is_not_saved(meter_history):
    consumer, meter, readings = meter_history
    anomaly = detect_reading_anomaly(reading=readings[-1], detector=StubDetector(False))
    assert anomaly is None
    assert ConsumptionAnomaly.objects.count() == 0


@pytest.mark.django_db
def test_anomaly_prediction_is_saved_idempotently(meter_history):
    consumer, meter, readings = meter_history
    first = detect_reading_anomaly(reading=readings[-1], detector=StubDetector(True))
    second = detect_reading_anomaly(reading=readings[-1], detector=StubDetector(True))
    assert first is not None
    assert second is not None
    assert first.pk == second.pk
    assert ConsumptionAnomaly.objects.count() == 1


@pytest.mark.django_db
def test_employee_can_review_anomaly(client, meter_history):
    consumer, meter, readings = meter_history
    anomaly = detect_reading_anomaly(reading=readings[-1], detector=StubDetector(True))
    employee = User.objects.create_user(
        username="anomaly_employee",
        password="StrongPass123!",
        role=User.Role.EMPLOYEE,
    )
    client.force_login(employee)
    response = client.post(
        reverse("anomaly_review_action", kwargs={"anomaly_id": anomaly.pk}),
        {"action": "confirm", "comment": "Проверено"},
    )
    assert response.status_code == 302
    anomaly.refresh_from_db()
    assert anomaly.status == ConsumptionAnomaly.Status.CONFIRMED
    assert anomaly.review_comment == "Проверено"
