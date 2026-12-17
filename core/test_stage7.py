import re
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from consumers.models import Consumer, Meter, MeterReading, SupplyObject

User = get_user_model()


@pytest.mark.django_db
def test_seed_demo_is_idempotent():
    call_command(
        "seed_demo",
        employee_password="EmployeeTestPassword123!",
        consumer_password="ConsumerTestPassword123!",
    )
    first_consumers = Consumer.objects.count()
    first_users = User.objects.count()

    call_command(
        "seed_demo",
        employee_password="EmployeeTestPassword123!",
        consumer_password="ConsumerTestPassword123!",
    )

    assert Consumer.objects.count() == first_consumers
    assert User.objects.count() == first_users
    assert User.objects.filter(username="employee_demo", role=User.Role.EMPLOYEE).exists()
    assert User.objects.filter(username="consumer_demo", role=User.Role.CONSUMER).exists()
    employee = User.objects.get(username="employee_demo")
    messages = set(employee.notifications.values_list("message", flat=True))
    assert any("Лицевой счёт: A-1001" in message and "Договор: K-1001" in message for message in messages)
    assert any("Лицевой счёт: A-1003" in message and "Прибор: M-0003" in message for message in messages)


@pytest.mark.django_db
def test_seed_demo_provides_enough_history_for_ml(settings, tmp_path):
    settings.ML_MODELS_DIR = tmp_path
    call_command(
        "seed_demo",
        employee_password="EmployeeTestPassword123!",
        consumer_password="ConsumerTestPassword123!",
    )
    call_command("train_anomaly_model")
    assert (tmp_path / "consumption_anomaly.joblib").exists()
    assert (tmp_path / "consumption_anomaly.json").exists()


@pytest.mark.django_db
def test_employee_dashboard_preserves_all_actions_and_routes(client):
    employee = User.objects.create_user(username="dashboard_actions_employee", role=User.Role.EMPLOYEE)
    client.force_login(employee)

    response = client.get(reverse("employee_dashboard"))
    assert response.status_code == 200
    html = response.content.decode()
    routes = (
        "consumer_create", "supply_object_create", "contract_create", "meter_create",
        "consumer_access_list", "anomaly_list", "ocr_check", "operations_dashboard", "analytics_dashboard",
    )
    assert html.count('data-preview="') == len(routes)
    for route in routes:
        assert re.search(rf'href="{re.escape(reverse(route))}"\s+data-preview="preview-{route}"', html)
        assert f'id="preview-{route}"' in html
    assert 'id="preview-meter_create">' in html
    assert 'id="preview-ocr_check" hidden>' in html
    assert "Серийный номер" in html
    assert f'href="{reverse("meter_reading_review")}"' in html
    assert 'href="/" class="btn btn-outline-secondary">На главную' in html


@pytest.mark.django_db
def test_employee_dashboard_searches_contract_and_meter_and_limits_default_results(client):
    employee = User.objects.create_user(username="consumer_search_employee", role=User.Role.EMPLOYEE)
    for index in range(7):
        consumer = Consumer.objects.create(
            account_number=f"A-SEARCH-{index}",
            full_name=f"Потребитель {index}",
            address=f"ул. Тестовая, {index}",
            contract_number=f"K-SEARCH-{index}",
        )
        if index == 6:
            supply_object = SupplyObject.objects.create(consumer=consumer, address=consumer.address)
            Meter.objects.create(
                supply_object=supply_object, serial_number="M-UNIQUE-6000", install_date=date(2026, 1, 1),
            )

    client.force_login(employee)
    default_response = client.get(reverse("employee_dashboard"))
    assert len(default_response.context["consumers"]) == 5

    response = client.get(reverse("employee_dashboard"), {"q": "M-UNIQUE-6000"})
    assert list(response.context["consumers"].values_list("account_number", flat=True)) == ["A-SEARCH-6"]


@pytest.mark.django_db
def test_consumer_detail_shows_only_three_latest_confirmed_readings(client):
    employee = User.objects.create_user(username="three_readings_employee", role=User.Role.EMPLOYEE)
    consumer = Consumer.objects.create(
        account_number="A-THREE", full_name="Три показания", address="ул. Тестовая, 1",
        contract_number="K-THREE",
    )
    for index in range(5):
        MeterReading.objects.create(
            consumer=consumer, reading_date=f"2026-0{index + 1}-01", value=100 + index,
            status=MeterReading.Status.CONFIRMED,
        )
    client.force_login(employee)
    response = client.get(reverse("consumer_detail", args=[consumer.pk]))
    assert len(response.context["readings"]) == 3
    assert [reading.value for reading in response.context["readings"]] == [104, 103, 102]

