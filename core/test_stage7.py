import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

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
