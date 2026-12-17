from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from consumers.models import Consumer

from .models import ConnectionApplication, NetworkObject, Repair


def estimate_connection_cost(power_kw: Decimal) -> Decimal:
    rate = Decimal(str(getattr(settings, "CONNECTION_RATE_PER_KW", "1000.00")))
    return (power_kw * rate).quantize(Decimal("0.01"))


def create_connection_application(
    *,
    consumer: Consumer,
    requested_power_kw: Decimal,
    address: str,
    notes: str = "",
) -> ConnectionApplication:
    return ConnectionApplication.objects.create(
        consumer=consumer,
        applicant_name=consumer.full_name,
        address=address,
        requested_power_kw=requested_power_kw,
        estimated_cost=estimate_connection_cost(requested_power_kw),
        notes=notes,
    )


def update_repair_status(*, repair: Repair, status: str) -> Repair:
    repair.status = status
    repair.completed_at = timezone.now() if status == Repair.Status.COMPLETED else None
    repair.save(update_fields=["status", "completed_at"])

    network_object = repair.network_object
    if status == Repair.Status.IN_PROGRESS:
        network_object.status = NetworkObject.Status.REPAIR
    elif status == Repair.Status.COMPLETED:
        network_object.status = NetworkObject.Status.ACTIVE
    elif status == Repair.Status.CANCELLED and network_object.status == NetworkObject.Status.REPAIR:
        network_object.status = NetworkObject.Status.ACTIVE
    network_object.save(update_fields=["status"])
    return repair
