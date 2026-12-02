from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from billing.models import Invoice
from consumers.anomaly_services import build_anomaly_features, readings_before
from consumers.models import Consumer, ConsumptionAnomaly, MeterReading, ReadingCorrection
from integrations.ml.anomaly_detector import ConsumptionAnomalyDetector


def may_correct_reading(reading: MeterReading | None) -> bool:
    if reading is None or reading.status != MeterReading.Status.CONFIRMED:
        return False
    # Older invoices store values without reading IDs. Protect both ends of each invoice.
    return not Invoice.objects.filter(consumer_id=reading.consumer_id).filter(
        Q(previous_reading=reading.value) | Q(current_reading=reading.value)
    ).exists()


@transaction.atomic
def correct_anomalous_reading(
    *, anomaly: ConsumptionAnomaly, employee, expected: Decimal, value: Decimal, reason: str,
) -> ReadingCorrection:
    if not employee.is_employee:
        raise ValidationError("Исправлять показания может только сотрудник.")
    Consumer.objects.select_for_update().get(pk=anomaly.consumer_id)
    anomaly = ConsumptionAnomaly.objects.select_for_update().get(pk=anomaly.pk)
    reading = MeterReading.objects.select_for_update().filter(pk=anomaly.reading_id).first()
    if reading is None or reading.consumer_id != anomaly.consumer_id or not may_correct_reading(reading):
        raise ValidationError("Исправление недоступно: показание отсутствует, не подтверждено или могло быть использовано в счёте.")
    if reading.value != expected:
        raise ValidationError("Показание уже изменилось. Сверьте текущее значение и повторите исправление.")
    if value == reading.value:
        raise ValidationError("Введите новое значение показания.")

    history = MeterReading.objects.filter(
        consumer_id=reading.consumer_id, meter_id=reading.meter_id, status=MeterReading.Status.CONFIRMED,
    )
    if history.filter(reading_date=reading.reading_date, value=value).exclude(pk=reading.pk).exists():
        raise ValidationError("Такое показание за эту дату уже подтверждено.")
    earlier = readings_before(reading)
    previous = history.filter(earlier).order_by("-reading_date", "-created_at", "-pk").first()
    following = history.exclude(earlier).exclude(pk=reading.pk).order_by("reading_date", "created_at", "pk").first()
    if previous and value < previous.value:
        raise ValidationError("Новое показание не может быть меньше предыдущего.")
    if following and value > following.value:
        raise ValidationError("Новое показание не может быть больше следующего.")

    reading.value = value
    reading.save(update_fields=["value"])
    model_path = Path(settings.ML_MODELS_DIR) / "consumption_anomaly.joblib"
    prediction = None
    if model_path.exists():
        features = build_anomaly_features(history.filter(earlier | Q(pk=reading.pk)))
        if features:
            prediction = ConsumptionAnomalyDetector(model_path=model_path).predict(features[-1])

    rechecked = prediction is not None and prediction.is_anomaly is not None and prediction.score is not None
    anomaly.status = ConsumptionAnomaly.Status.REVIEWING
    fields = ["status"]
    if rechecked:
        anomaly.anomaly_score = prediction.score
        anomaly.model_version = prediction.model_version or "unknown"
        anomaly.description = prediction.explanation
        fields.extend(["anomaly_score", "model_version", "description"])
    anomaly.save(update_fields=fields)

    return ReadingCorrection.objects.create(
        anomaly=anomaly, employee=employee, previous_value=expected,
        corrected_value=value, reason=reason, ml_rechecked=rechecked,
    )
