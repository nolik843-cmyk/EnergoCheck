from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise

from django.db.models import Q

from consumers.models import ConsumptionAnomaly, Meter, MeterReading
from integrations.ml.anomaly_detector import MODEL_VERSION


@dataclass(frozen=True)
class AnomalyCard:
    anomaly: ConsumptionAnomaly
    meter: Meter | None
    previous: MeterReading | None
    consumption: Decimal | None
    recent_consumptions: tuple[Decimal, ...]
    average: Decimal | None
    ratio: Decimal | None
    percent_change: Decimal | None
    ocr_percent: Decimal | None
    algorithm: str | None


def build_anomaly_card(anomaly: ConsumptionAnomaly) -> AnomalyCard:
    reading = anomaly.reading
    meter = anomaly.meter or (reading.meter if reading else None)
    history = MeterReading.objects.filter(
        consumer_id=anomaly.consumer_id,
        meter=meter,
        status=MeterReading.Status.CONFIRMED,
    )
    if reading:
        history = history.filter(
            Q(reading_date__lt=reading.reading_date)
            | Q(reading_date=reading.reading_date, created_at__lt=reading.created_at)
            | Q(reading_date=reading.reading_date, created_at=reading.created_at, pk__lt=reading.pk)
        )
    else:
        history = history.filter(reading_date__lt=anomaly.period)

    # Four preceding readings give at most three baseline intervals.
    recent = list(history.order_by("-reading_date", "-created_at", "-pk")[:4])
    previous = recent[0] if recent else None
    multiplier = meter.multiplier if meter else Decimal(1)
    consumption = None
    if reading and previous and reading.value >= previous.value:
        consumption = (reading.value - previous.value) * multiplier
    recent_consumptions = tuple(
        (end.value - start.value) * multiplier
        for start, end in pairwise(reversed(recent))
        if end.value >= start.value
    )
    average = sum(recent_consumptions, Decimal(0)) / len(recent_consumptions) if recent_consumptions else None
    ratio = consumption / average if consumption is not None and average and average > 0 else None
    confidence = reading.recognition_confidence if reading else None

    return AnomalyCard(
        anomaly=anomaly,
        meter=meter,
        previous=previous,
        consumption=consumption,
        recent_consumptions=recent_consumptions,
        average=average,
        ratio=ratio,
        percent_change=(ratio - 1) * 100 if ratio is not None else None,
        ocr_percent=confidence * 100 if confidence is not None else None,
        algorithm="IsolationForest" if anomaly.model_version == MODEL_VERSION else None,
    )
