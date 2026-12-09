from __future__ import annotations

from decimal import Decimal

from pathlib import Path

from django.conf import settings
from django.db.models import Q, QuerySet
from django.utils import timezone

from integrations.ml.anomaly_detector import ConsumptionAnomalyDetector

from .models import ConsumptionAnomaly, MeterReading


def readings_before(reading: MeterReading) -> Q:
    return (
        Q(reading_date__lt=reading.reading_date)
        | Q(reading_date=reading.reading_date, created_at__lt=reading.created_at)
        | Q(reading_date=reading.reading_date, created_at=reading.created_at, pk__lt=reading.pk)
    )


def build_anomaly_features(readings: QuerySet[MeterReading]) -> list[list[float]]:
    confirmed = list(
        readings.filter(status=MeterReading.Status.CONFIRMED)
        .order_by("reading_date", "created_at", "pk")
        .only("reading_date", "value")
    )
    if len(confirmed) < 2:
        return []

    features: list[list[float]] = []
    history: list[Decimal] = []
    previous_reading = confirmed[0]
    for reading in confirmed[1:]:
        consumption = reading.value - previous_reading.value
        absolute_change = abs(consumption - history[-1]) if history else Decimal("0")
        relative_change = (
            absolute_change / abs(history[-1])
            if history and history[-1] != Decimal("0")
            else Decimal("0")
        )
        rolling = history[-2:] + [consumption]
        days_in_period = max((reading.reading_date - previous_reading.reading_date).days, 1)
        features.append(
            [
                float(consumption),
                float(absolute_change),
                float(relative_change),
                float(sum(rolling, Decimal("0")) / len(rolling)),
                float(reading.reading_date.month),
                float(days_in_period),
            ]
        )
        history.append(consumption)
        previous_reading = reading
    return features


def build_training_features(readings: QuerySet[MeterReading]) -> list[list[float]]:
    features: list[list[float]] = []
    meter_ids = list(
        readings.filter(meter__isnull=False)
        .values_list("meter_id", flat=True)
        .distinct()
    )
    for meter_id in meter_ids:
        features.extend(build_anomaly_features(readings.filter(meter_id=meter_id)))

    consumer_ids_without_meter = list(
        readings.filter(meter__isnull=True)
        .values_list("consumer_id", flat=True)
        .distinct()
    )
    for consumer_id in consumer_ids_without_meter:
        features.extend(
            build_anomaly_features(
                readings.filter(meter__isnull=True, consumer_id=consumer_id)
            )
        )
    return features


def build_reading_features(reading: MeterReading) -> list[float]:
    readings = reading.consumer.meter_readings.all()
    if reading.meter_id is not None:
        readings = readings.filter(meter_id=reading.meter_id)
    else:
        readings = readings.filter(meter__isnull=True)
    features = build_anomaly_features(readings)
    return features[-1] if features else []


def detect_reading_anomaly(
    *, reading: MeterReading, detector: ConsumptionAnomalyDetector
) -> ConsumptionAnomaly | None:
    features = build_reading_features(reading)
    prediction = detector.predict(features) if features else None
    if (
        prediction is None
        or prediction.is_anomaly is not True
        or prediction.score is None
    ):
        return None
    anomaly, _created = ConsumptionAnomaly.objects.update_or_create(
        reading=reading,
        defaults={
            "consumer": reading.consumer,
            "meter": reading.meter,
            "period": reading.reading_date,
            "anomaly_score": prediction.score,
            "description": prediction.explanation,
            "model_version": prediction.model_version or "unknown",
            "detected_at": timezone.now(),
        },
    )
    return anomaly


def detect_with_saved_model(reading: MeterReading) -> ConsumptionAnomaly | None:
    model_path = Path(settings.ML_MODELS_DIR) / "consumption_anomaly.joblib"
    if not model_path.exists():
        return None
    detector = ConsumptionAnomalyDetector(model_path=model_path)
    return detect_reading_anomaly(reading=reading, detector=detector)
