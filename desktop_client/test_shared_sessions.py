import json
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from billing.models import Tariff
from consumers.models import Consumer, Meter, MeterReading, SupplyObject
from desktop_client.workspace_protocol import form_request, parse_document
from operations.models import NetworkObject

User = get_user_model()


@pytest.fixture
def desktop_users(db):
    consumer_user = User.objects.create_user(username="native_consumer", password="StrongPass123!", role=User.Role.CONSUMER)
    employee = User.objects.create_user(username="native_employee", password="StrongPass123!", role=User.Role.EMPLOYEE)
    consumer = Consumer.objects.create(user=consumer_user, account_number="NATIVE-A", full_name="Desktop абонент",
                                       address="ул. Тестовая, 1", contract_number="NATIVE-C", tariff_rate=Decimal("5.00"))
    supply = SupplyObject.objects.create(consumer=consumer, address=consumer.address)
    meter = Meter.objects.create(supply_object=supply, serial_number="NATIVE-M", install_date=date(2026, 1, 1))
    return consumer_user, employee, consumer, meter


def login_desktop(username):
    client = Client(enforce_csrf_checks=True)
    token = client.get(reverse("desktop_csrf")).json()["csrfToken"]
    response = client.post(reverse("desktop_login"), data=json.dumps({"username": username, "password": "StrongPass123!"}),
                           content_type="application/json", HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 200
    return client


def submit_page(client, route, fields):
    page = client.get(route)
    assert page.status_code == 200
    body = parse_document(page.content.decode()).find("body")
    matching = [n for n in body.walk() if n.tag == "form" and n.find("input") and
                any(child.attrs.get("name") == "csrfmiddlewaretoken" for child in n.walk())]
    form = matching[-1]
    token = next(n.attrs["value"] for n in form.walk() if n.tag == "input" and n.attrs.get("name") == "csrfmiddlewaretoken")
    request = form_request("http://testserver" + route, "POST", [("csrfmiddlewaretoken", token), *fields])
    return client.post(route, request.data, content_type="application/x-www-form-urlencoded")


@pytest.mark.django_db
def test_desktop_session_can_submit_web_form_and_employee_sees_shared_reading(desktop_users):
    user, employee, consumer, meter = desktop_users
    native = login_desktop(user.username)
    page = native.get(reverse("consumer_dashboard"))
    doc = parse_document(page.content.decode())
    assert any(n.attrs.get("href") == reverse("my_meter_reading_create") for n in doc.walk())
    response = submit_page(native, reverse("my_meter_reading_create"), [
        ("meter", str(meter.pk)), ("reading_date", "2026-03-01"), ("value", "150.000"),
    ])
    assert response.status_code == 302
    assert MeterReading.objects.filter(consumer=consumer, meter=meter, value=Decimal("150.000")).exists()
    web = Client()
    web.force_login(employee)
    response = web.get(reverse("consumer_detail", args=[consumer.pk]))
    assert response.status_code == 200
    assert any(reading.value == Decimal("150.000") for reading in response.context["readings"])
    assert native.get(reverse("billing_dashboard")).status_code == 302


@pytest.mark.django_db
def test_desktop_employee_sections_and_shared_tariff_edit(desktop_users):
    _, employee, _, _ = desktop_users
    native = login_desktop(employee.username)
    for route in ("employee_dashboard", "consumer_list", "consumer_access_list", "billing_dashboard",
                  "analytics_dashboard", "operations_dashboard", "anomaly_list", "ocr_check", "meter_reading_review"):
        response = native.get(reverse(route))
        assert response.status_code == 200
        assert parse_document(response.content.decode()).find("body") is not None
    tariff = Tariff.objects.create(name="Начальный тариф", price_per_kwh=Decimal("5.00"), valid_from=date(2026, 1, 1))
    response = submit_page(native, reverse("tariff_edit", args=[tariff.pk]), [
        ("name", "Обновлённый тариф"), ("price_per_kwh", "6.00"), ("valid_from", "2026-01-01"), ("is_active", "on"),
    ])
    assert response.status_code == 302
    tariff.refresh_from_db()
    assert tariff.price_per_kwh == Decimal("6.00")
    obj = NetworkObject.objects.create(name="ТП-1", address="Адрес")
    response = submit_page(native, reverse("network_object_edit", args=[obj.pk]), [
        ("name", "ТП-2"), ("address", "Адрес"), ("object_type", "Подстанция"), ("status", "ACTIVE"),
    ])
    assert response.status_code == 302
    obj.refresh_from_db()
    assert obj.name == "ТП-2"


@pytest.mark.django_db
def test_desktop_and_browser_get_same_photo_errors(desktop_users):
    user, _, consumer, meter = desktop_users
    route = reverse("my_photo_reading_create")
    fields = [("meter", str(meter.pk)), ("reading_date", "1900-10-01")]
    native = submit_page(login_desktop(user.username), route, fields)
    browser = Client()
    browser.force_login(user)
    web = browser.post(route, dict(fields))
    assert native.status_code == web.status_code == 200
    assert native.context["form"].errors == web.context["form"].errors
    assert set(web.context["form"].errors) == {"reading_date", "photo"}
    assert "Показание не отправлено" in native.content.decode()
    assert not consumer.meter_readings.exists()
