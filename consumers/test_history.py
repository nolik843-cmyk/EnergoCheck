from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.urls import reverse
from PIL import Image
from io import BytesIO

from consumers.models import Consumer, Meter, MeterReading, SupplyObject
from operations.models import NetworkObject, Repair


@pytest.mark.django_db
def test_employee_finds_retired_meter_and_can_filter_address_history(client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    user = get_user_model()
    employee = user.objects.create_user(username="history_employee", role=user.Role.EMPLOYEE)
    owner = user.objects.create_user(username="history_owner", role=user.Role.CONSUMER)
    consumer = Consumer.objects.create(user=owner, account_number="H-1", contract_number="H-C", full_name="Тест")
    network = NetworkObject.objects.create(name="ТП-34", address="Сетевая, 1")
    supply = SupplyObject.objects.create(consumer=consumer, address="Мира, 1", network_object=network)
    meter = Meter.objects.create(
        supply_object=supply, serial_number="HISTORY-03", install_date=date(2026, 1, 1), status=Meter.Status.RETIRED,
    )
    reading = MeterReading.objects.create(
        consumer=consumer, meter=meter, reading_date=date(2026, 2, 1), value=Decimal("10"),
        recognized_value=Decimal("11"), status=MeterReading.Status.REJECTED, source=MeterReading.Source.PHOTO,
    )
    photo = BytesIO()
    Image.new("RGB", (20, 20)).save(photo, format="PNG")
    reading.photo.save("history.png", ContentFile(photo.getvalue()))
    Repair.objects.create(
        network_object=network, title="Замена кабеля", planned_start=date(2026, 2, 1), planned_end=date(2026, 2, 3),
    )
    client.force_login(employee)
    results = client.get(reverse("meter_search"), {"q": "tory-03"})
    assert list(results.context["page"]) == [meter]
    detail = client.get(reverse("meter_history", args=[meter.pk]))
    assert list(detail.context["page"]) == [reading]
    assert "Отклонено" in detail.content.decode()
    photo_url = reverse("reading_photo", args=[reading.pk])
    assert f'src="{photo_url}"' in detail.content.decode()
    original = client.get(photo_url)
    assert original["Content-Type"] == "image/png"
    assert b"".join(original.streaming_content) == photo.getvalue()
    overall_url = reverse("consumer_reading_history", args=[consumer.pk])
    assert overall_url in client.get(reverse("consumer_detail", args=[consumer.pk])).content.decode()
    overall = client.get(overall_url)
    assert list(overall.context["page"]) == [reading]
    assert f'src="{photo_url}"' in overall.content.decode()
    history = client.get(reverse("supply_history", args=[supply.pk]), {"kind": "repairs", "start": "2026-02-02"})
    assert "Замена кабеля" in history.content.decode()
    hidden = client.get(reverse("supply_history", args=[supply.pk]), {"kind": "readings", "start": "2026-02-02"})
    assert not list(hidden.context["page"])
    client.force_login(owner)
    assert client.get(overall_url).status_code == 302
    assert client.get(reverse("meter_history", args=[meter.pk])).status_code == 302
    assert client.get(reverse("reading_photo", args=[reading.pk])).status_code == 302
