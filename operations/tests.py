from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from consumers.models import Consumer
from operations.forms import ConnectionReviewForm
from operations.models import ConnectionApplication, NetworkObject, Repair
from operations.services import estimate_connection_cost, update_repair_status

User = get_user_model()


@pytest.fixture
def operation_users(db):
    consumer_user = User.objects.create_user(
        username="ops_consumer", password="StrongPass123!", role=User.Role.CONSUMER
    )
    consumer = Consumer.objects.create(
        user=consumer_user,
        account_number="OPS-A",
        full_name="Заявитель",
        address="ул. Нового подключения, 1",
        contract_number="OPS-C",
        tariff_rate=Decimal("5.00"),
    )
    employee = User.objects.create_user(
        username="ops_employee", password="StrongPass123!", role=User.Role.EMPLOYEE
    )
    return consumer_user, consumer, employee


@pytest.mark.django_db
def test_connection_estimate_is_deterministic(settings):
    settings.CONNECTION_RATE_PER_KW = "1000.00"
    assert estimate_connection_cost(Decimal("15.50")) == Decimal("15500.00")


@pytest.mark.django_db
def test_consumer_creates_application_for_self(client, operation_users, settings):
    settings.CONNECTION_RATE_PER_KW = "1000.00"
    user, consumer, employee = operation_users
    client.force_login(user)
    response = client.post(reverse("connection_application_create"), {
        "requested_power_kw": "10.00",
        "address": "ул. Нового подключения, 2",
        "notes": "Новый объект",
    })
    assert response.status_code == 302
    application = ConnectionApplication.objects.get()
    assert application.consumer == consumer
    assert application.applicant_name == consumer.full_name
    assert application.estimated_cost == Decimal("10000.00")
    assert application.status == ConnectionApplication.Status.NEW


@pytest.mark.django_db
def test_consumer_application_list_contains_only_own(client, operation_users):
    user, consumer, employee = operation_users
    ConnectionApplication.objects.create(
        consumer=consumer,
        applicant_name=consumer.full_name,
        address=consumer.address,
        requested_power_kw=Decimal("5.00"),
    )
    other_user = User.objects.create_user(
        username="ops_other", password="StrongPass123!", role=User.Role.CONSUMER
    )
    other_consumer = Consumer.objects.create(
        user=other_user,
        account_number="OPS-B",
        full_name="Другой",
        address="ул. Другая, 1",
        contract_number="OPS-C2",
        tariff_rate=Decimal("5.00"),
    )
    ConnectionApplication.objects.create(
        consumer=other_consumer,
        applicant_name=other_consumer.full_name,
        address=other_consumer.address,
        requested_power_kw=Decimal("7.00"),
    )
    client.force_login(user)
    response = client.get(reverse("my_connection_applications"))
    assert response.status_code == 200
    assert list(response.context["applications"]) == list(consumer.connection_applications.all())


@pytest.mark.django_db
def test_employee_reviews_connection_application(client, operation_users):
    user, consumer, employee = operation_users
    application = ConnectionApplication.objects.create(
        consumer=consumer,
        applicant_name=consumer.full_name,
        address=consumer.address,
        requested_power_kw=Decimal("5.00"),
    )
    client.force_login(employee)
    response = client.post(
        reverse("connection_application_review", kwargs={"pk": application.pk}),
        {
            "status": ConnectionApplication.Status.APPROVED,
            "estimated_cost": "5000.00",
            "technical_conditions": "Установить прибор учёта и вводной автомат.",
            "decision_comment": "Одобрено в учебном режиме.",
        },
    )
    assert response.status_code == 302
    application.refresh_from_db()
    assert application.status == ConnectionApplication.Status.APPROVED
    assert "прибор" in application.technical_conditions


@pytest.mark.django_db
def test_repair_updates_network_object_status():
    network_object = NetworkObject.objects.create(name="ТП-1", address="ул. Сетевая, 1")
    repair = Repair.objects.create(
        network_object=network_object,
        title="Замена оборудования",
        planned_start=date(2026, 12, 1),
        planned_end=date(2026, 12, 2),
    )
    update_repair_status(repair=repair, status=Repair.Status.IN_PROGRESS)
    network_object.refresh_from_db()
    assert network_object.status == NetworkObject.Status.REPAIR

    update_repair_status(repair=repair, status=Repair.Status.COMPLETED)
    repair.refresh_from_db()
    network_object.refresh_from_db()
    assert repair.completed_at is not None
    assert network_object.status == NetworkObject.Status.ACTIVE


@pytest.mark.django_db
def test_consumer_cannot_open_employee_operations_dashboard(client, operation_users):
    user, consumer, employee = operation_users
    client.force_login(user)
    assert client.get(reverse("operations_dashboard")).status_code == 302


@pytest.mark.django_db
def test_connection_review_rejects_negative_cost(operation_users):
    user, consumer, employee = operation_users
    application = ConnectionApplication.objects.create(
        consumer=consumer,
        applicant_name=consumer.full_name,
        address=consumer.address,
        requested_power_kw=Decimal("5.00"),
    )
    form = ConnectionReviewForm(
        data={
            "status": ConnectionApplication.Status.REVIEWING,
            "estimated_cost": "-1.00",
            "technical_conditions": "",
            "decision_comment": "",
        },
        instance=application,
    )
    assert not form.is_valid()
    assert "estimated_cost" in form.errors
