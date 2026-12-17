import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from consumers.models import Consumer

User = get_user_model()


@pytest.mark.django_db
def test_consumer_login_redirects_directly_to_consumer_dashboard(client):
    user = User.objects.create_user(
        username="consumer_login_test",
        password="StrongPass123!",
        role=User.Role.CONSUMER,
    )
    Consumer.objects.create(
        user=user,
        account_number="LOGIN-A1",
        full_name="Тестовый потребитель",
        address="Тестовый адрес",
        contract_number="LOGIN-C1",
        tariff_rate="5.00",
    )

    response = client.post(
        reverse("login"),
        {"username": "consumer_login_test", "password": "StrongPass123!"},
    )

    assert response.status_code == 302
    assert response.url == reverse("consumer_dashboard")


@pytest.mark.django_db
def test_employee_login_redirects_directly_to_employee_dashboard(client):
    User.objects.create_user(
        username="employee_login_test",
        password="StrongPass123!",
        role=User.Role.EMPLOYEE,
    )

    response = client.post(
        reverse("login"),
        {"username": "employee_login_test", "password": "StrongPass123!"},
    )

    assert response.status_code == 302
    assert response.url == reverse("employee_dashboard")


@pytest.mark.django_db
def test_unlinked_consumer_sees_clear_login_error(client):
    User.objects.create_user(
        username="consumer_without_profile",
        password="StrongPass123!",
        role=User.Role.CONSUMER,
    )

    response = client.post(
        reverse("login"),
        {"username": "consumer_without_profile", "password": "StrongPass123!"},
    )

    assert response.status_code == 200
    assert "не привязана к активному лицевому счёту" in response.content.decode("utf-8")
