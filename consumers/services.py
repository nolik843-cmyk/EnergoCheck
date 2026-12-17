from __future__ import annotations

import hashlib
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from integrations.meter_ocr import MeterReadingRecognizer
from integrations.meter_ocr.base import RecognitionResult
from integrations.meter_ocr.uploads import recognize_upload
from core.date_validation import MIN_BUSINESS_DATE, validate_not_future_date

from .models import Consumer, Contract, Meter, MeterReading, SupplyObject


MIN_READING_DATE = MIN_BUSINESS_DATE


def validate_reading_date(reading_date: date | str, meter: Meter | None) -> None:
    reading_date = date.fromisoformat(reading_date) if isinstance(reading_date, str) else reading_date
    validate_not_future_date(reading_date)
    if meter is not None:
        installed = meter.install_date
        installed = date.fromisoformat(installed) if isinstance(installed, str) else installed
        if reading_date < installed:
            raise ValidationError(f"Дата показания раньше даты установки прибора ({installed:%d.%m.%Y}).")


def get_active_consumers() -> QuerySet[Consumer]:
    return Consumer.objects.filter(is_active=True).select_related("user")


def get_confirmed_readings(consumer: Consumer) -> QuerySet[MeterReading]:
    return consumer.meter_readings.filter(
        status=MeterReading.Status.CONFIRMED,
    ).order_by("-reading_date", "-created_at", "-pk")


def get_consumer_by_id(pk: int) -> Consumer:
    return Consumer.objects.get(pk=pk)


def create_consumer(
    *,
    account_number: str,
    full_name: str,
    address: str,
    contract_number: str,
    tariff_rate: Decimal,
    phone: str = "",
    user=None,
) -> Consumer:
    return Consumer.objects.create(
        user=user,
        account_number=account_number,
        full_name=full_name,
        address=address,
        phone=phone,
        contract_number=contract_number,
        tariff_rate=tariff_rate,
        is_active=True,
    )


def create_meter_reading(
    consumer: Consumer,
    reading_date: date,
    value: Decimal,
) -> MeterReading:
    validate_not_future_date(reading_date)
    return MeterReading.objects.create(
        consumer=consumer,
        reading_date=reading_date,
        value=value,
    )


@transaction.atomic
def submit_manual_reading(
    *,
    consumer: Consumer,
    reading_date: date,
    value: Decimal,
    meter: Meter | None = None,
    entered_by=None,
) -> MeterReading:
    if meter is not None and meter.supply_object.consumer_id != consumer.id:
        raise ValidationError("Выбранный прибор учета не принадлежит потребителю.")

    validate_reading_date(reading_date, meter)
    Consumer.objects.select_for_update().get(pk=consumer.pk)
    readings = MeterReading.objects.filter(consumer=consumer, reading_date=reading_date)
    if meter is not None:
        readings = readings.filter(meter=meter)
    if readings.filter(value=value).exists():
        raise ValidationError("Показание с такой датой и значением уже передано.")

    confirmed = MeterReading.objects.filter(
        consumer=consumer,
        status=MeterReading.Status.CONFIRMED,
    )
    if meter is not None:
        confirmed = confirmed.filter(meter=meter)
    previous = confirmed.order_by("-reading_date", "-created_at").first()
    status = MeterReading.Status.CONFIRMED
    confirmed_at = timezone.now()
    if previous is not None and value < previous.value:
        status = MeterReading.Status.PENDING_REVIEW
        confirmed_at = None

    reading = MeterReading.objects.create(
        consumer=consumer,
        meter=meter,
        reading_date=reading_date,
        value=value,
        source=(
            MeterReading.Source.EMPLOYEE
            if entered_by is not None and getattr(entered_by, "is_employee", False)
            else MeterReading.Source.MANUAL
        ),
        status=status,
        confirmed_at=confirmed_at,
    )
    if reading.status == MeterReading.Status.CONFIRMED:
        from .anomaly_services import detect_with_saved_model
        detect_with_saved_model(reading)
    return reading


def get_readings_pending_review() -> QuerySet[MeterReading]:
    return MeterReading.objects.filter(status=MeterReading.Status.PENDING_REVIEW).select_related(
        "consumer", "meter"
    )


@transaction.atomic
def review_meter_reading(
    *,
    reading: MeterReading,
    approved: bool,
    reviewer,
    comment: str = "",
    corrected_value: Decimal | None = None,
) -> MeterReading:
    Consumer.objects.select_for_update().get(pk=reading.consumer_id)
    reading = MeterReading.objects.select_for_update().get(pk=reading.pk)
    if reading.status != MeterReading.Status.PENDING_REVIEW:
        raise ValidationError("Это показание уже рассмотрено.")
    if approved:
        validate_reading_date(reading.reading_date, reading.meter)
    update_fields = ["status", "review_comment", "confirmed_at"]

    if approved and corrected_value is not None:
        if corrected_value < Decimal("0.000"):
            raise ValidationError("Исправленное показание не может быть отрицательным.")

        previous = MeterReading.objects.filter(
            consumer=reading.consumer,
            status=MeterReading.Status.CONFIRMED,
            reading_date__lte=reading.reading_date,
        ).exclude(pk=reading.pk)
        if reading.meter_id is not None:
            previous = previous.filter(meter=reading.meter)
        previous = previous.order_by("-reading_date", "-created_at").first()
        if previous is not None and corrected_value < previous.value:
            raise ValidationError(
                f"Исправленное показание не может быть меньше предыдущего ({previous.value})."
            )

        reading.value = corrected_value
        update_fields.append("value")

    if approved and MeterReading.objects.filter(
        consumer_id=reading.consumer_id,
        meter_id=reading.meter_id,
        reading_date=reading.reading_date,
        value=reading.value,
        status=MeterReading.Status.CONFIRMED,
    ).exists():
        raise ValidationError("Такое показание за эту дату уже подтверждено. Повторную запись можно отклонить.")

    reading.status = MeterReading.Status.CONFIRMED if approved else MeterReading.Status.REJECTED
    reading.review_comment = comment
    reading.confirmed_at = timezone.now() if approved else None
    reading.save(update_fields=update_fields)

    if approved:
        from .anomaly_services import detect_with_saved_model

        detect_with_saved_model(reading)
    return reading


def recognize_photo_reading(
    *,
    consumer: Consumer,
    meter: Meter,
    reading_date: date,
    photo,
    recognizer: MeterReadingRecognizer,
    entered_by=None,
    confidence_threshold: Decimal | None = None,
) -> MeterReading:
    if meter.supply_object.consumer_id != consumer.id:
        raise ValidationError("Выбранный прибор учета не принадлежит потребителю.")

    validate_reading_date(reading_date, meter)
    previous = (
        MeterReading.objects.filter(
            consumer=consumer,
            meter=meter,
            status=MeterReading.Status.CONFIRMED,
            reading_date__lte=reading_date,
        )
        .order_by("-reading_date", "-created_at", "-pk")
        .first()
    )
    result = recognize_upload(
        photo, recognizer=recognizer,
        previous_value=previous.value if previous is not None else meter.commissioning_reading,
        expected_serial=meter.serial_number,
        registered_serials=tuple(Meter.objects.values_list("serial_number", flat=True)),
        require_serial_match=entered_by is not None and getattr(entered_by, "is_consumer", False),
    )
    return _save_ocr_reading(
        consumer=consumer,
        meter=meter,
        reading_date=reading_date,
        source=MeterReading.Source.PHOTO,
        photo=photo,
        result=result,
        confidence_threshold=confidence_threshold,
    )


def import_camera_photo(
    *,
    meter: Meter,
    reading_date: date,
    image_path: Path,
    recognizer: MeterReadingRecognizer,
    confidence_threshold: Decimal | None = None,
) -> MeterReading | None:
    validate_reading_date(reading_date, meter)
    content = image_path.read_bytes()
    checksum = hashlib.sha256(content).hexdigest()
    existing = MeterReading.objects.filter(photo_checksum=checksum).first()
    if existing is not None:
        return existing

    upload = SimpleUploadedFile(
        image_path.name,
        content,
        content_type="image/jpeg",
    )
    with tempfile.NamedTemporaryFile(suffix=image_path.suffix, delete=True) as temporary_file:
        temporary_file.write(content)
        temporary_file.flush()
        previous = (
            meter.readings.filter(
                status=MeterReading.Status.CONFIRMED,
                reading_date__lte=reading_date,
            )
            .order_by("-reading_date", "-created_at")
            .first()
        )
        result = recognizer.recognize(
            Path(temporary_file.name),
            previous_value=previous.value if previous is not None else meter.commissioning_reading,
        )

    try:
        image = Image.open(upload)
        image.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationError("Файл не является корректным изображением.") from exc

    return _save_ocr_reading(
        consumer=meter.supply_object.consumer, meter=meter, reading_date=reading_date,
        source=MeterReading.Source.CAMERA, photo=upload, result=result,
        confidence_threshold=confidence_threshold, checksum=checksum,
    )


@transaction.atomic
def _save_ocr_reading(
    *, consumer: Consumer, meter: Meter, reading_date: date, source: str, photo,
    result: RecognitionResult, confidence_threshold: Decimal | None, checksum: str | None = None,
) -> MeterReading:
    Consumer.objects.select_for_update().get(pk=consumer.pk)
    if checksum:
        existing = MeterReading.objects.filter(photo_checksum=checksum).first()
        if existing is not None:
            return existing
    if result.value is not None:
        duplicate = MeterReading.objects.filter(
            consumer=consumer, meter=meter, reading_date=reading_date, value=result.value,
        ).filter(
            Q(status=MeterReading.Status.CONFIRMED)
            | Q(status=MeterReading.Status.PENDING_REVIEW, recognized_value__isnull=False)
        ).order_by("-created_at", "-pk").first()
        if duplicate is not None:
            if source == MeterReading.Source.CAMERA:
                return duplicate
            raise ValidationError("Такое показание по этому прибору за эту дату уже передано.")

    threshold = confidence_threshold or settings.METER_OCR_CONFIDENCE_THRESHOLD
    status = (
        MeterReading.Status.CONFIRMED
        if result.value is not None and not result.requires_review
        and result.confidence is not None and result.confidence >= threshold
        else MeterReading.Status.PENDING_REVIEW
    )
    photo.seek(0)
    try:
        with transaction.atomic():
            reading = MeterReading.objects.create(
                consumer=consumer, meter=meter, reading_date=reading_date,
                value=result.value if result.value is not None else Decimal(0),
                source=source, status=status, photo=photo, photo_checksum=checksum,
                photo_filename=photo.name if checksum else "",
                recognized_value=result.value, recognition_confidence=result.confidence,
                recognition_segment_quality=result.segment_quality,
                review_comment=result.diagnostic,
                confirmed_at=timezone.now() if status == MeterReading.Status.CONFIRMED else None,
            )
    except IntegrityError:
        if checksum:
            existing = MeterReading.objects.filter(photo_checksum=checksum).first()
            if existing is not None:
                return existing
        raise
    if reading.status == MeterReading.Status.CONFIRMED:
        from .anomaly_services import detect_with_saved_model
        detect_with_saved_model(reading)
    return reading


def create_supply_object(**kwargs) -> SupplyObject:
    return SupplyObject.objects.create(**kwargs)


def create_contract(**kwargs) -> Contract:
    return Contract.objects.create(**kwargs)


def create_meter(**kwargs) -> Meter:
    return Meter.objects.create(**kwargs)


def calculate_monthly_bill(consumer: Consumer, delta_kwh: Decimal) -> Decimal:
    return (delta_kwh * consumer.tariff_rate).quantize(Decimal("0.01"))
