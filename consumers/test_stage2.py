from decimal import Decimal
from io import BytesIO

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image

from consumers.models import Consumer, Meter, MeterReading, SupplyObject
from integrations.meter_ocr.fake import FakeMeterReadingRecognizer
from consumers.services import recognize_photo_reading, review_meter_reading

User = get_user_model()


@pytest.fixture
def consumer_with_meter(db):
    user = User.objects.create_user(
        username="meter_consumer", password="StrongPass123!", role=User.Role.CONSUMER
    )
    consumer = Consumer.objects.create(
        user=user,
        account_number="METER-A",
        full_name="Потребитель показаний",
        address="ул. Счётчиков, 1",
        contract_number="METER-C",
        tariff_rate=Decimal("5.00"),
    )
    obj = SupplyObject.objects.create(consumer=consumer, address=consumer.address)
    meter = Meter.objects.create(
        supply_object=obj,
        serial_number="METER-001",
        install_date="2026-01-01",
    )
    return user, consumer, meter


@pytest.mark.django_db
def test_consumer_can_submit_own_manual_reading(client, consumer_with_meter):
    user, consumer, meter = consumer_with_meter
    client.force_login(user)
    response = client.post(reverse("my_meter_reading_create"), {
        "meter": meter.pk,
        "reading_date": "2026-11-01",
        "value": "150.000",
    })
    assert response.status_code == 302
    reading = MeterReading.objects.get(consumer=consumer)
    assert reading.meter == meter
    assert reading.value == Decimal("150.000")
    assert reading.source == MeterReading.Source.MANUAL


@pytest.mark.django_db
def test_consumer_reaches_photo_upload_from_reading_form(client, consumer_with_meter):
    user, _, _ = consumer_with_meter
    client.force_login(user)
    manual = reverse("my_meter_reading_create")
    photo = reverse("my_photo_reading_create")

    dashboard = client.get(reverse("consumer_dashboard")).content.decode()
    assert f'href="{manual}"' in dashboard
    assert f'href="{photo}"' not in dashboard
    assert f'href="{photo}"' in client.get(manual).content.decode()
    assert f'href="{manual}" class="btn btn-outline-secondary">Назад' in client.get(photo).content.decode()


@pytest.mark.django_db
def test_consumer_cannot_submit_reading_for_another_meter(client, consumer_with_meter):
    user, consumer, _ = consumer_with_meter
    other = Consumer.objects.create(
        account_number="METER-B", full_name="Другой",
        address="ул. Другая, 2", contract_number="METER-C2",
        tariff_rate=Decimal("5.00"),
    )
    obj = SupplyObject.objects.create(consumer=other, address=other.address)
    other_meter = Meter.objects.create(
        supply_object=obj, serial_number="METER-OTHER", install_date="2026-01-01"
    )
    client.force_login(user)
    response = client.post(reverse("my_meter_reading_create"), {
        "meter": other_meter.pk,
        "reading_date": "2026-11-01",
        "value": "100.000",
    })
    assert response.status_code == 200
    assert not MeterReading.objects.filter(consumer=consumer).exists()


@pytest.mark.django_db
def test_photo_service_uses_real_temporary_file(consumer_with_meter, tmp_path):
    _, consumer, meter = consumer_with_meter
    image_buffer = BytesIO()
    Image.new("RGB", (30, 30), color="white").save(image_buffer, format="JPEG")
    photo = SimpleUploadedFile("reading.jpg", image_buffer.getvalue(), content_type="image/jpeg")
    reading = recognize_photo_reading(
        consumer=consumer,
        meter=meter,
        reading_date="2026-11-01",
        photo=photo,
        recognizer=FakeMeterReadingRecognizer(Decimal("321.500")),
    )
    assert reading.recognized_value == Decimal("321.500")
    assert reading.status == MeterReading.Status.CONFIRMED


@pytest.mark.django_db
@override_settings(METER_OCR_BACKEND="fake")
def test_consumer_photo_page_accepts_image(client, consumer_with_meter):
    user, consumer, meter = consumer_with_meter
    image_buffer = BytesIO()
    Image.new("RGB", (30, 30), color="white").save(image_buffer, format="JPEG")
    photo = SimpleUploadedFile("reading.jpg", image_buffer.getvalue(), content_type="image/jpeg")
    client.force_login(user)
    response = client.post(reverse("my_photo_reading_create"), {
        "meter": meter.pk,
        "reading_date": "2026-11-02",
        "photo": photo,
    })
    assert response.status_code == 200
    reading = MeterReading.objects.get(consumer=consumer)
    assert reading.source == MeterReading.Source.PHOTO
    assert reading.status == MeterReading.Status.PENDING_REVIEW



@pytest.mark.django_db
def test_employee_can_correct_pending_ocr_reading(consumer_with_meter):
    user, consumer, meter = consumer_with_meter
    MeterReading.objects.create(
        consumer=consumer,
        meter=meter,
        reading_date="2026-11-01",
        value=Decimal("1126.000"),
        status=MeterReading.Status.CONFIRMED,
    )
    pending = MeterReading.objects.create(
        consumer=consumer,
        meter=meter,
        reading_date="2026-12-01",
        value=Decimal("0.001"),
        recognized_value=Decimal("0.001"),
        recognition_confidence=Decimal("0.3161"),
        source=MeterReading.Source.PHOTO,
        status=MeterReading.Status.PENDING_REVIEW,
    )
    reviewer = User.objects.create_user(
        username="ocr_reviewer",
        password="StrongPass123!",
        role=User.Role.EMPLOYEE,
    )

    review_meter_reading(
        reading=pending,
        approved=True,
        reviewer=reviewer,
        comment="Исправлено по фотографии.",
        corrected_value=Decimal("1390.000"),
    )

    pending.refresh_from_db()
    assert pending.status == MeterReading.Status.CONFIRMED
    assert pending.value == Decimal("1390.000")
    assert pending.recognized_value == Decimal("0.001")


@pytest.mark.django_db
def test_employee_cannot_correct_reading_below_previous(consumer_with_meter):
    user, consumer, meter = consumer_with_meter
    MeterReading.objects.create(
        consumer=consumer,
        meter=meter,
        reading_date="2026-11-01",
        value=Decimal("1126.000"),
        status=MeterReading.Status.CONFIRMED,
    )
    pending = MeterReading.objects.create(
        consumer=consumer,
        meter=meter,
        reading_date="2026-12-01",
        value=Decimal("0.001"),
        source=MeterReading.Source.PHOTO,
        status=MeterReading.Status.PENDING_REVIEW,
    )
    reviewer = User.objects.create_user(
        username="ocr_reviewer_low",
        password="StrongPass123!",
        role=User.Role.EMPLOYEE,
    )

    with pytest.raises(ValidationError, match="меньше предыдущего"):
        review_meter_reading(
            reading=pending,
            approved=True,
            reviewer=reviewer,
            corrected_value=Decimal("1000.000"),
        )
