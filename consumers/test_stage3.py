from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from billing.services import create_invoice_for_consumer
from consumers.anomaly_services import (
    build_anomaly_features,
    build_training_features,
    detect_reading_anomaly,
)
from consumers.models import Consumer, ConsumptionAnomaly, Meter, MeterReading, SupplyObject
from employee.anomaly_cards import build_anomaly_card
from integrations.ml.anomaly_detector import MODEL_VERSION, AnomalyPrediction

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
@pytest.mark.parametrize(("action", "expected_status"), [
    ("confirm", ConsumptionAnomaly.Status.CONFIRMED),
    ("reject", ConsumptionAnomaly.Status.REJECTED),
])
def test_employee_can_review_anomaly(client, meter_history, action, expected_status):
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
        {"action": action, "comment": "Проверено"},
    )
    assert response.status_code == 302
    anomaly.refresh_from_db()
    assert anomaly.status == expected_status
    assert anomaly.review_comment == "Проверено"


def test_card_compares_only_intervals_before_the_anomalous_reading(meter_history):
    consumer, meter, readings = meter_history
    current = readings[-1]
    current.value = Decimal(308)
    current.save(update_fields=["value"])
    meter.multiplier = Decimal(2)
    meter.save(update_fields=["multiplier"])
    anomaly = detect_reading_anomaly(reading=current, detector=StubDetector(True))
    other_meter = Meter.objects.create(
        supply_object=meter.supply_object, serial_number="OTHER", install_date=date(2026, 1, 1),
    )
    for other, day, status in [
        (other_meter, date(2026, 5, 28), MeterReading.Status.CONFIRMED),
        (meter, date(2026, 5, 29), MeterReading.Status.REJECTED),
        (meter, date(2026, 5, 30), MeterReading.Status.PENDING_REVIEW),
        (meter, current.reading_date, MeterReading.Status.CONFIRMED),
        (meter, date(2026, 7, 1), MeterReading.Status.CONFIRMED),
    ]:
        MeterReading.objects.create(
            consumer=consumer, meter=other, reading_date=day, value=999, status=status,
        )

    card = build_anomaly_card(anomaly)
    assert card.previous == readings[-2]
    assert card.consumption == Decimal(252)
    assert card.recent_consumptions == (Decimal(42), Decimal(40), Decimal(42))
    assert card.average == Decimal(124) / 3
    assert card.ratio == Decimal(252) / card.average
    assert card.percent_change == (card.ratio - 1) * 100


def test_anomaly_list_renders_data_and_handles_missing_links(client, meter_history):
    consumer, meter, readings = meter_history
    current = readings[-1]
    current.value = Decimal(308)
    current.source = MeterReading.Source.PHOTO
    current.recognized_value = Decimal(307)
    current.recognition_confidence = Decimal("0.8225")
    current.photo = "meter-readings/demo.jpg"
    current.save()
    anomaly = detect_reading_anomaly(reading=current, detector=StubDetector(True))
    anomaly.model_version = MODEL_VERSION
    anomaly.review_comment = "Проверить фото"
    anomaly.save()
    ConsumptionAnomaly.objects.create(
        consumer=consumer, period=date(2026, 7, 1), anomaly_score=Decimal("0.6"),
        description="Старая запись", model_version="unknown",
    )
    employee = User.objects.create_user(username="cards_employee", role=User.Role.EMPLOYEE)
    client.force_login(employee)

    response = client.get(reverse("anomaly_list"))
    assert response.status_code == 200
    html = response.content.decode()
    for expected in (
        consumer.full_name, meter.serial_number, "1 мая 2026 — 1 июня 2026",
        "182 кВт·ч", "308 кВт·ч", "126 кВт·ч", "21 → 20 → 21 кВт·ч",
        "20,67 кВт·ч", "×6,10 (+509,68%)", "Фотография", "307 кВт·ч", "82,25%",
        'src="/media/meter-readings/demo.jpg"', "IsolationForest", MODEL_VERSION,
        "Оценка нетипичности", "0,90000", "Обнаружено", "Проверить фото",
        "Старая запись", "Недостаточно истории для сравнения.", "Нет данных",
    ):
        assert expected in html
    assert html.count("Результат OCR") == 1
    assert html.count("Уверенность OCR") == 1
    assert html.count("<img ") == 1


def test_card_keeps_zero_consumption_and_omits_comparison_to_zero(meter_history):
    consumer, meter, readings = meter_history
    MeterReading.objects.filter(meter=meter).update(value=Decimal(0))
    current = MeterReading.objects.get(pk=readings[-1].pk)
    anomaly = detect_reading_anomaly(reading=current, detector=StubDetector(True))

    card = build_anomaly_card(anomaly)
    assert card.consumption == 0
    assert card.average == 0
    assert card.ratio is None
    assert card.percent_change is None


@pytest.fixture
def correction_case(client, meter_history, settings, tmp_path):
    settings.ML_MODELS_DIR = tmp_path
    _, _, readings = meter_history
    current = readings[-1]
    current.source = MeterReading.Source.PHOTO
    current.photo = "meter-readings/demo.jpg"
    current.recognized_value = Decimal(202)
    current.recognition_confidence = Decimal("0.8225")
    current.save()
    anomaly = detect_reading_anomaly(reading=current, detector=StubDetector(True))
    employee = User.objects.create_user(username="correcting_employee", role=User.Role.EMPLOYEE)
    client.force_login(employee)
    url = reverse("anomaly_correct_reading", kwargs={"anomaly_id": anomaly.pk})
    return current, anomaly, employee, url


def test_employee_corrects_reading_and_rechecks_ml(client, correction_case, settings, monkeypatch):
    current, anomaly, employee, url = correction_case
    MeterReading.objects.create(
        consumer=current.consumer, meter=current.meter, reading_date=date(2026, 7, 1), value=250,
    )
    (settings.ML_MODELS_DIR / "consumption_anomaly.joblib").touch()

    class Detector:
        def __init__(self, *, model_path):
            assert model_path.exists()

        def predict(self, features):
            assert features[0] == 18.125
            return AnomalyPrediction(False, Decimal("0.42000"), MODEL_VERSION, "Расход в пределах профиля.")

    monkeypatch.setattr("employee.reading_corrections.ConsumptionAnomalyDetector", Detector)
    assert "Исправить показание" in client.get(reverse("anomaly_list")).content.decode()
    assert client.get(url).status_code == 405
    response = client.post(url, {"expected": "202.000", "value": "200,125", "reason": "Сверено с фото"}, follow=True)

    current.refresh_from_db()
    anomaly.refresh_from_db()
    correction = anomaly.corrections.get()
    assert current.value == Decimal("200.125")
    assert current.recognized_value == Decimal(202)
    assert current.recognition_confidence == Decimal("0.8225")
    assert current.photo.name == "meter-readings/demo.jpg"
    assert correction.employee == employee
    assert correction.previous_value == Decimal(202)
    assert correction.corrected_value == Decimal("200.125")
    assert correction.reason == "Сверено с фото"
    assert correction.ml_rechecked
    assert anomaly.status == ConsumptionAnomaly.Status.REVIEWING
    assert anomaly.anomaly_score == Decimal("0.42000")
    for expected in ("18,125", "Сверено с фото", "Расход в пределах профиля.", "0,42000"):
        assert expected in response.content.decode()


@pytest.mark.parametrize(("previous", "current"), [(182, 202), (202, 230)])
def test_billed_reading_cannot_be_corrected(client, correction_case, previous, current):
    reading, anomaly, _, url = correction_case
    create_invoice_for_consumer(
        reading.consumer, "2026-06", Decimal(previous), Decimal(current), date(2026, 7, 10),
    )

    response = client.post(url, {"expected": "202", "value": "200", "reason": "Сверено"}, follow=True)
    assert "Исправить показание" not in response.content.decode()
    assert "могло быть использовано в счёте" in response.content.decode()
    reading.refresh_from_db()
    assert reading.value == 202
    assert not anomaly.corrections.exists()


def test_correction_without_model_keeps_prior_score_labeled(client, correction_case):
    reading, anomaly, _, url = correction_case
    response = client.post(url, {"expected": "202", "value": "200", "reason": "Сверено"}, follow=True)
    assert "Оценка нетипичности до исправления" in response.content.decode()
    assert not anomaly.corrections.get().ml_rechecked
    assert MeterReading.objects.get(pk=reading.pk).value == 200


@pytest.mark.parametrize(("expected", "value", "reason"), [
    ("201", "200", "Устаревшее значение"),
    ("202", "180", "Меньше предыдущего"),
    ("202", "251", "Больше следующего"),
    ("202", "200", ""),
])
def test_invalid_correction_does_not_change_reading(client, correction_case, expected, value, reason):
    reading, anomaly, _, url = correction_case
    MeterReading.objects.create(
        consumer=reading.consumer, meter=reading.meter, reading_date=date(2026, 7, 1), value=250,
    )
    client.post(url, {"expected": expected, "value": value, "reason": reason})
    reading.refresh_from_db()
    assert reading.value == 202
    assert not anomaly.corrections.exists()
