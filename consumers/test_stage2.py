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
from integrations.meter_ocr.base import RecognitionResult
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


def test_employee_dashboard_links_to_pending_readings_queue(client, consumer_with_meter):
    _, consumer, meter = consumer_with_meter
    for status in (
        MeterReading.Status.PENDING_REVIEW,
        MeterReading.Status.PENDING_REVIEW,
        MeterReading.Status.CONFIRMED,
    ):
        MeterReading.objects.create(
            consumer=consumer, meter=meter, reading_date="2026-12-10", value=1478, status=status,
        )
    employee = User.objects.create_user(username="pending_readings_employee", role=User.Role.EMPLOYEE)
    client.force_login(employee)

    dashboard = client.get(reverse("employee_dashboard")).content.decode()
    queue_url = reverse("meter_reading_review")
    assert f'href="{queue_url}"' in dashboard
    assert "Показания на проверке (2)" in dashboard
    queue = client.get(queue_url)
    assert queue.status_code == 200
    assert len(queue.context["readings"]) == 2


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


@pytest.mark.parametrize(("serials", "error"), [
    ({"METER001"}, None),
    ({"METER90"}, "На фотографии номер другого или неизвестного прибора"),
    ({"METER001", "METER999"}, "На фотографии номер другого или неизвестного прибора"),
    (set(), "Не удалось сверить номер прибора"),
])
def test_consumer_photo_checks_printed_serial(
    client, consumer_with_meter, monkeypatch, settings, tmp_path, serials, error,
):
    user, consumer, meter = consumer_with_meter
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.ML_MODELS_DIR = tmp_path

    class Recognizer(FakeMeterReadingRecognizer):
        def read_serial_numbers(self, path):
            return serials

    monkeypatch.setattr("consumers.views.get_meter_reading_recognizer", lambda: Recognizer(Decimal(1478)))
    client.force_login(user)
    image = BytesIO()
    Image.new("RGB", (30, 30), "white").save(image, format="PNG")
    response = client.post(reverse("my_photo_reading_create"), {
        "meter": meter.pk, "reading_date": "2026-12-10",
        "photo": SimpleUploadedFile("reading.png", image.getvalue(), content_type="image/png"),
    })
    assert response.status_code == 200
    if error:
        assert "Показание не отправлено" in response.content.decode()
        assert error in response.content.decode()
        assert not consumer.meter_readings.exists()
        assert not settings.MEDIA_ROOT.exists()
    else:
        assert consumer.meter_readings.get().status == MeterReading.Status.CONFIRMED
        assert "Показание отправлено" in response.content.decode()


def test_photo_form_shows_all_reasons_for_failed_submission(client, consumer_with_meter):
    user, consumer, meter = consumer_with_meter
    client.force_login(user)
    response = client.post(reverse("my_photo_reading_create"), {
        "meter": meter.pk, "reading_date": "1900-10-01",
    })
    html = response.content.decode()
    assert "Показание не отправлено" in html
    assert "раньше даты установки прибора" in html
    assert "Фотография счётчика" in html
    assert set(response.context["form"].errors) == {"reading_date", "photo"}
    assert not consumer.meter_readings.exists()


@pytest.mark.parametrize(("reading_date", "error"), [
    ("1899-12-31", "не раньше 1 января 1900 года"),
    ("1900-10-01", "раньше даты установки прибора"),
])
def test_reading_forms_reject_dates_before_meter_installation(
    client, consumer_with_meter, monkeypatch, reading_date, error,
):
    user, consumer, meter = consumer_with_meter
    client.force_login(user)
    image = BytesIO()
    Image.new("RGB", (30, 30), "white").save(image, format="PNG")

    class NoOCR:
        def recognize(self, *_args, **_kwargs):
            pytest.fail("The invalid date reached OCR")

    monkeypatch.setattr("consumers.views.get_meter_reading_recognizer", NoOCR)
    for route, fields in (
        ("my_meter_reading_create", {"value": "1516"}),
        ("my_photo_reading_create", {
            "photo": SimpleUploadedFile("reading.png", image.getvalue(), content_type="image/png"),
        }),
    ):
        response = client.post(reverse(route), {
            "meter": meter.pk, "reading_date": reading_date, **fields,
        })
        assert error in response.content.decode()
    assert not consumer.meter_readings.exists()


def test_repeated_recognized_photo_does_not_create_another_pending_reading(consumer_with_meter, settings, tmp_path):
    _, consumer, meter = consumer_with_meter
    settings.MEDIA_ROOT = tmp_path / "media"
    image = BytesIO()
    Image.new("RGB", (30, 30), "white").save(image, format="PNG")

    def submit():
        return recognize_photo_reading(
            consumer=consumer, meter=meter, reading_date="2026-12-10",
            photo=SimpleUploadedFile("reading.png", image.getvalue(), content_type="image/png"),
            recognizer=FakeMeterReadingRecognizer(Decimal(1478), confidence=Decimal("0.40")),
        )

    assert submit().status == MeterReading.Status.PENDING_REVIEW
    with pytest.raises(ValidationError, match="уже передано"):
        submit()
    assert MeterReading.objects.filter(consumer=consumer).count() == 1


def test_review_does_not_confirm_a_second_identical_reading(consumer_with_meter):
    _, consumer, meter = consumer_with_meter
    employee = User.objects.create_user(username="duplicate_review_employee", role=User.Role.EMPLOYEE)
    first, duplicate = [
        MeterReading.objects.create(
            consumer=consumer, meter=meter, reading_date="2026-12-10", value=1478,
            status=MeterReading.Status.PENDING_REVIEW,
        )
        for _ in range(2)
    ]
    review_meter_reading(reading=first, approved=True, reviewer=employee)
    with pytest.raises(ValidationError, match="уже подтверждено"):
        review_meter_reading(reading=duplicate, approved=True, reviewer=employee)
    duplicate.refresh_from_db()
    assert duplicate.status == MeterReading.Status.PENDING_REVIEW
    review_meter_reading(reading=duplicate, approved=False, reviewer=employee, comment="Повторная отправка.")
    assert list(meter.readings.filter(status=MeterReading.Status.CONFIRMED)) == [first]


@pytest.mark.parametrize(("confidence", "quality", "expected"), [
    (Decimal("0.90"), None, "90,00%"),
    (None, Decimal("0.7241"), "72,41%"),
    (None, None, "Нет оценки EasyOCR"),
])
def test_employee_ocr_check_displays_results_without_creating_readings(
    client, consumer_with_meter, monkeypatch, settings, tmp_path, confidence, quality, expected,
):
    user, consumer, meter = consumer_with_meter
    settings.MEDIA_ROOT = tmp_path / "media"
    MeterReading.objects.create(
        consumer=consumer, meter=meter, reading_date="2026-12-01", value=1390,
    )
    employee = User.objects.create_user(username="ocr_check_employee", role=User.Role.EMPLOYEE)
    url = reverse("ocr_check")
    client.force_login(user)
    assert client.get(url).status_code == 302
    client.force_login(employee)
    assert url in client.get(reverse("employee_dashboard")).content.decode()

    class Recognizer:
        def recognize(self, path, previous_value):
            assert path.is_file()
            assert previous_value == Decimal(1390)
            return RecognitionResult(
                Decimal(1432), confidence, "01432", "test", requires_review=True, segment_quality=quality,
            )

    monkeypatch.setattr("employee.views.get_meter_reading_recognizer", Recognizer)
    image_buffer = BytesIO()
    Image.new("RGB", (30, 30), color="white").save(image_buffer, format="PNG")

    response = client.post(url, {
        "meter": meter.pk,
        "photo": SimpleUploadedFile("reading.png", image_buffer.getvalue(), content_type="image/png"),
    })
    html = response.content.decode()
    assert response.status_code == 200
    assert "1432 кВт·ч" in html
    assert expected in html
    assert "Ручная проверка при отправке" in html
    assert 'src="data:image/jpeg;base64,' in html
    assert MeterReading.objects.count() == 1
    assert not settings.MEDIA_ROOT.exists()

    employee_reading = recognize_photo_reading(
        consumer=consumer, meter=meter, reading_date="2026-12-10",
        photo=SimpleUploadedFile("reading.png", image_buffer.getvalue(), content_type="image/png"),
        recognizer=Recognizer(),
    )
    assert employee_reading.value == Decimal(1432)
    employee_reading.refresh_from_db()
    assert employee_reading.recognition_confidence == confidence
    assert employee_reading.recognition_segment_quality == quality
    assert employee_reading.status == MeterReading.Status.PENDING_REVIEW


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
