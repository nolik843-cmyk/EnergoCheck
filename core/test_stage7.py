import re

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from consumers.models import Consumer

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
@pytest.mark.parametrize("role", [User.Role.EMPLOYEE, User.Role.CONSUMER])
def test_authenticated_roles_can_open_exception_guide(client, role):
    route = reverse("exception_guide")
    assert client.get(route).status_code == 302
    user = User.objects.create_user(username="exception_guide_user", role=role)
    if user.is_consumer:
        Consumer.objects.create(user=user, account_number="GUIDE-A", contract_number="GUIDE-C")
    client.force_login(user)
    dashboard = reverse("employee_dashboard" if user.is_employee else "consumer_dashboard")
    assert f'href="{route}"' in client.get(dashboard).content.decode()
    response = client.get(route)
    assert response.status_code == 200
    html = response.content.decode()
    assert all(f"UC-{number:02d}." in html for number in range(1, 8))
    assert html.count('<h2 class="h6">E') == 14
