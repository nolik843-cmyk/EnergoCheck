from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.urls import reverse

from billing.models import Invoice
from consumers.models import Consumer, Contract, SupplyObject
from employee.forms import ContractForm, MeterForm

User = get_user_model()


@pytest.fixture
def consumers(db):
    first = Consumer.objects.create(
        account_number="STAGE1-A", full_name="Первый", address="Адрес 1",
        contract_number="STAGE1-C1", tariff_rate=Decimal("5.00"),
    )
    second = Consumer.objects.create(
        account_number="STAGE1-B", full_name="Второй", address="Адрес 2",
        contract_number="STAGE1-C2", tariff_rate=Decimal("5.00"),
    )
    return first, second


@pytest.mark.django_db
def test_contract_cannot_reference_another_consumers_object(consumers):
    first, second = consumers
    obj = SupplyObject.objects.create(consumer=second, address="Адрес 2")
    contract = Contract(
        consumer=first, supply_object=obj, number="INVALID-C1",
        start_date=date(2026, 1, 1),
    )
    with pytest.raises(ValidationError):
        contract.full_clean()


@pytest.mark.django_db
def test_contract_date_range_is_validated(consumers):
    first, _ = consumers
    obj = SupplyObject.objects.create(consumer=first, address="Адрес 1")
    form = ContractForm(data={
        "consumer": first.pk, "supply_object": obj.pk, "number": "BAD-DATE",
        "start_date": "2026-12-01", "end_date": "2026-01-01", "status": "ACTIVE",
    })
    assert not form.is_valid()


@pytest.mark.django_db
def test_meter_rejects_nonpositive_multiplier(consumers):
    first, _ = consumers
    obj = SupplyObject.objects.create(consumer=first, address="Адрес 1")
    form = MeterForm(data={
        "supply_object": obj.pk, "serial_number": "STAGE1-M",
        "model_name": "", "meter_type": "Электросчётчик",
        "install_date": "2026-01-01", "commissioning_reading": "0",
        "multiplier": "0", "phase_count": 1, "status": "ACTIVE",
    })
    assert not form.is_valid()


@pytest.mark.django_db
def test_unlinked_consumer_dashboard_does_not_crash(client):
    user = User.objects.create_user(
        username="unlinked_stage1", password="StrongPass123!",
        role=User.Role.CONSUMER,
    )
    client.force_login(user)
    assert client.get(reverse("consumer_dashboard")).status_code == 404


@pytest.mark.django_db
def test_staff_can_search_and_edit_consumer(client, consumers):
    first, second = consumers
    employee = User.objects.create_user(
        username="stage1_employee", password="StrongPass123!",
        role=User.Role.EMPLOYEE,
    )
    client.force_login(employee)
    response = client.get(reverse("consumer_list"), {"q": "STAGE1-A"})
    assert response.status_code == 200
    assert first in response.context["consumers"]
    assert second not in response.context["consumers"]
    response = client.get(reverse("consumer_edit", kwargs={"pk": first.pk}))
    assert response.status_code == 200


@pytest.mark.django_db
def test_consumer_cannot_edit_staff_catalogues(client, consumers):
    first, _ = consumers
    user = User.objects.create_user(
        username="stage1_consumer", password="StrongPass123!",
        role=User.Role.CONSUMER,
    )
    first.user = user
    first.save(update_fields=["user"])
    client.force_login(user)
    assert client.get(reverse("consumer_edit", kwargs={"pk": first.pk})).status_code == 302


@pytest.mark.django_db
def test_staff_can_link_consumer_account(client):
    employee = User.objects.create_user(
        username="stage1_link_employee", password="StrongPass123!", role=User.Role.EMPLOYEE
    )
    consumer_user = User.objects.create_user(
        username="stage1_link_consumer", password="StrongPass123!", role=User.Role.CONSUMER
    )
    client.force_login(employee)
    response = client.post(reverse("consumer_create"), {
        "user": consumer_user.pk,
        "account_number": "STAGE1-LINK",
        "full_name": "Привязанный потребитель",
        "address": "Адрес связи",
        "contract_number": "STAGE1-LINK-C",
        "tariff_rate": "5.00",
        "is_active": "on",
    })
    assert response.status_code == 302
    assert Consumer.objects.get(account_number="STAGE1-LINK").user == consumer_user


@pytest.mark.django_db
def test_same_user_cannot_be_linked_to_two_consumers():
    consumer_user = User.objects.create_user(
        username="stage1_unique_link", password="StrongPass123!", role=User.Role.CONSUMER
    )
    Consumer.objects.create(
        user=consumer_user, account_number="STAGE1-ONE", full_name="Первый связанный",
        address="Адрес", contract_number="STAGE1-ONE-C", tariff_rate=Decimal("5.00")
    )
    from employee.forms import ConsumerCreateForm
    form = ConsumerCreateForm(data={
        "user": consumer_user.pk,
        "account_number": "STAGE1-TWO",
        "full_name": "Второй связанный",
        "address": "Адрес 2",
        "contract_number": "STAGE1-TWO-C",
        "tariff_rate": "5.00",
        "is_active": "on",
    })
    assert not form.is_valid()


@pytest.mark.django_db
def test_unknown_consumer_reading_page_returns_404(client):
    employee = User.objects.create_user(
        username="stage1_missing_consumer",
        password="StrongPass123!",
        role=User.Role.EMPLOYEE,
    )
    client.force_login(employee)
    response = client.get(
        reverse("meter_reading_create", kwargs={"consumer_id": 999999})
    )
    assert response.status_code == 404


@pytest.mark.django_db
def test_staff_can_create_consumer_with_new_login_and_phone(client):
    employee = User.objects.create_user(
        username="stage1_new_account_employee",
        password="StrongPass123!",
        role=User.Role.EMPLOYEE,
    )
    client.force_login(employee)
    response = client.post(reverse("consumer_create"), {
        "user": "",
        "new_username": "created_from_consumer_form",
        "new_password": "StrongConsumerPass123!",
        "account_number": "STAGE1-NEW-LOGIN",
        "full_name": "Новый потребитель",
        "address": "ул. Новая, 1",
        "phone": "+7 927 123-45-67",
        "contract_number": "STAGE1-NEW-C",
        "tariff_rate": "6.20",
        "is_active": "on",
    })
    assert response.status_code == 302
    consumer = Consumer.objects.get(account_number="STAGE1-NEW-LOGIN")
    assert consumer.phone == "+7 927 123-45-67"
    assert consumer.user.username == "created_from_consumer_form"
    assert consumer.user.check_password("StrongConsumerPass123!")
    assert consumer.user.role == User.Role.CONSUMER


def test_employee_creates_login_for_existing_account_and_consumer_sees_only_own_bill(client, consumers):
    first, second = consumers
    own_invoice, _ = [
        Invoice.objects.create(
            consumer=consumer, billing_period="2026-12", previous_reading=10,
            current_reading=20, tariff_rate=Decimal(5), due_date=date(2026, 12, 10),
        )
        for consumer in consumers
    ]
    employee = User.objects.create_user(username="access_employee", role=User.Role.EMPLOYEE)
    client.force_login(employee)
    dashboard = client.get(reverse("employee_dashboard"))
    assert reverse("consumer_access_list") in dashboard.content.decode()
    url = reverse("consumer_access_create", args=[first.pk])
    assert url in client.get(reverse("consumer_access_list")).content.decode()

    password = "K7m4_River!602"
    response = client.post(url, {
        "username": "new_portal_login", "password1": password, "password2": password,
        "role": User.Role.EMPLOYEE, "is_superuser": "on",
    }, follow=True)
    assert response.redirect_chain == [(reverse("consumer_access_list"), 302)]
    html = response.content.decode()
    assert "new_portal_login" in html
    assert first.account_number in html
    assert password not in html
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.user.is_consumer and not first.user.is_superuser
    assert first.user.check_password(password)
    assert second.user_id is None

    client.logout()
    assert client.login(username="new_portal_login", password=password)
    response = client.get(reverse("consumer_dashboard"))
    assert list(response.context["invoices"]) == [own_invoice]
    assert client.post(reverse("consumer_access_create", args=[second.pk]), {}).status_code == 302
    assert client.get(reverse("consumer_access_list")).status_code == 302


def test_employee_rejects_duplicate_login_and_second_access_for_same_account(client, consumers):
    first, second = consumers
    first.user = User.objects.create_user(username="taken_portal_login")
    first.save(update_fields=["user"])
    employee = User.objects.create_user(username="duplicates_employee", role=User.Role.EMPLOYEE)
    client.force_login(employee)
    password = "K7m4_River!602"
    response = client.post(reverse("consumer_access_create", args=[second.pk]), {
        "username": "TAKEN_PORTAL_LOGIN", "password1": password, "password2": password,
    })
    assert "username" in response.context["form"].errors
    response = client.post(reverse("consumer_access_create", args=[first.pk]), {
        "username": "unwanted_portal_login", "password1": password, "password2": password,
    })
    assert response.status_code == 302
    assert not User.objects.filter(username="unwanted_portal_login").exists()
    second.refresh_from_db()
    assert second.user_id is None


def test_employee_can_reset_consumer_password_but_cannot_reset_employee_login(client, consumers):
    first, second = consumers
    employee = User.objects.create_user(
        username="reset_employee", role=User.Role.EMPLOYEE, password="PreviousStaffPass!684",
    )
    first.user = User.objects.create_user(username="reset_portal", password="PreviousPortalPass!684")
    first.save(update_fields=["user"])
    second.user = employee
    second.save(update_fields=["user"])
    password = "G9p3_Autumn!721"
    payload = {"new_password1": password, "new_password2": password}
    client.force_login(first.user)
    own_url = reverse("consumer_access_password", args=[first.pk])
    assert client.post(own_url, payload).status_code == 302
    first.user.refresh_from_db()
    assert first.user.check_password("PreviousPortalPass!684")

    client.force_login(employee)
    assert client.post(reverse("consumer_access_password", args=[second.pk]), payload).status_code == 404
    page = client.get(own_url)
    assert page.status_code == 200
    html = page.content.decode()
    assert "reset_portal" in html
    assert "PreviousPortalPass!684" not in html
    assert first.user.password not in html
    response = client.post(own_url, payload, follow=True)
    assert response.redirect_chain == [(reverse("consumer_access_list"), 302)]
    assert password not in response.content.decode()
    assert not client.login(username="reset_portal", password="PreviousPortalPass!684")
    assert client.login(username="reset_portal", password=password)


def test_employee_renames_consumer_login_without_changing_password_or_account(client, consumers):
    first, second = consumers
    password = "G9p3_Autumn!721"
    first.user = User.objects.create_user(username="old_portal_login", password=password)
    first.save(update_fields=["user"])
    second.user = User.objects.create_user(username="taken_portal_login")
    second.save(update_fields=["user"])
    employee = User.objects.create_user(username="rename_employee", role=User.Role.EMPLOYEE)
    user_id = first.user_id
    url = reverse("consumer_access_login", args=[first.pk])
    client.force_login(first.user)
    assert client.post(url, {"username": "blocked_rename"}).status_code == 302
    client.force_login(employee)
    assert url in client.get(reverse("consumer_access_list")).content.decode()
    assert "old_portal_login" in client.get(url).content.decode()

    duplicate = client.post(url, {"username": "TAKEN_PORTAL_LOGIN"})
    assert "username" in duplicate.context["form"].errors
    response = client.post(url, {"username": "renamed_portal_login"}, follow=True)
    assert response.redirect_chain == [(reverse("consumer_access_list"), 302)]
    assert "renamed_portal_login" in response.content.decode()

    first.refresh_from_db()
    assert first.user_id == user_id
    assert first.user.username == "renamed_portal_login"
    client.logout()
    assert not client.login(username="old_portal_login", password=password)
    assert client.login(username="renamed_portal_login", password=password)
    assert client.get(reverse("consumer_dashboard")).context["consumer"] == first


@pytest.mark.parametrize("kind", ["consumer", "supply_object", "contract", "meter"])
def test_employee_can_delete_unused_catalogue_record(client, consumers, kind):
    from consumers.models import Meter

    consumer, _ = consumers
    records = {"consumer": consumer}
    if kind != "consumer":
        supply = SupplyObject.objects.create(consumer=consumer, address=consumer.address)
        records["supply_object"] = supply
        if kind == "contract":
            records[kind] = Contract.objects.create(
                consumer=consumer, supply_object=supply, number="DEMO-DELETE", start_date=date(2026, 1, 1),
            )
        if kind == "meter":
            records[kind] = Meter.objects.create(
                supply_object=supply, serial_number="DEMO-DELETE", install_date=date(2026, 1, 1),
            )
    instance = records[kind]
    url = reverse(f"{kind}_delete", args=[instance.pk])
    consumer_user = User.objects.create_user(username="catalogue_consumer", role=User.Role.CONSUMER)
    client.force_login(consumer_user)
    assert client.post(url).status_code == 302
    assert type(instance).objects.filter(pk=instance.pk).exists()

    employee = User.objects.create_user(username="catalogue_employee", role=User.Role.EMPLOYEE)
    client.force_login(employee)
    edit = client.get(reverse(f"{kind}_edit", args=[instance.pk]))
    assert url in edit.content.decode()
    assert client.get(url).status_code == 200
    assert type(instance).objects.filter(pk=instance.pk).exists()
    assert client.post(url).status_code == 302
    assert not type(instance).objects.filter(pk=instance.pk).exists()


def test_employee_cannot_delete_meter_with_readings(client, consumers):
    from consumers.models import Meter, MeterReading

    consumer, _ = consumers
    supply = SupplyObject.objects.create(consumer=consumer, address=consumer.address)
    meter = Meter.objects.create(supply_object=supply, serial_number="USED", install_date=date(2026, 1, 1))
    reading = MeterReading.objects.create(
        consumer=consumer, meter=meter, reading_date=date(2026, 1, 1), value=Decimal("10"),
    )
    employee = User.objects.create_user(username="blocked_catalogue_employee", role=User.Role.EMPLOYEE)
    client.force_login(employee)
    url = reverse("meter_delete", args=[meter.pk])
    response = client.post(url)
    assert response.status_code == 409
    assert "С записью связаны показания" in response.content.decode()
    reading.refresh_from_db()
    assert reading.meter_id == meter.pk
