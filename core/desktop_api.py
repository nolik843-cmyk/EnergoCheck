from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import ValidationError
from django.http import HttpRequest, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.http import require_GET, require_POST

from billing.models import Invoice
from consumers.models import Consumer, Meter
from consumers.services import (
    get_confirmed_readings,
    get_readings_pending_review,
    submit_manual_reading,
)


def _read_json(request: HttpRequest) -> dict:
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError("Некорректный JSON-запрос.") from exc
    if not isinstance(payload, dict):
        raise ValidationError("Тело запроса должно быть JSON-объектом.")
    return payload


def _error(message: str, *, status: int = 400) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message}, status=status)


@require_GET
def desktop_csrf(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"ok": True, "csrfToken": get_token(request)})


@require_POST
def desktop_login(request: HttpRequest) -> JsonResponse:
    try:
        payload = _read_json(request)
    except ValidationError as error:
        return _error(error.message)

    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    if not username or not password:
        return _error("Введите логин и пароль.")

    user = authenticate(request, username=username, password=password)
    if user is None:
        return _error("Неверный логин или пароль.", status=401)

    if user.is_consumer:
        consumer = Consumer.objects.filter(user=user, is_active=True).first()
        if consumer is None:
            return _error(
                "Учётная запись потребителя не привязана к активному лицевому счёту.",
                status=409,
            )

    login(request, user)
    return JsonResponse(
        {
            "ok": True,
            "role": user.role,
            "username": user.username,
        }
    )


@require_POST
def desktop_logout(request: HttpRequest) -> JsonResponse:
    if request.user.is_authenticated:
        logout(request)
    return JsonResponse({"ok": True})


@require_GET
def desktop_dashboard(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return _error("Требуется авторизация.", status=401)

    if request.user.is_consumer:
        consumer = (
            Consumer.objects.filter(user=request.user, is_active=True)
            .select_related("user")
            .first()
        )
        if consumer is None:
            return _error("Лицевой счёт потребителя не найден.", status=404)

        invoices = consumer.invoices.select_related("contract").order_by("-issued_at")[:10]
        readings = get_confirmed_readings(consumer)[:10]
        meters = (
            Meter.objects.filter(
                supply_object__consumer=consumer,
                status=Meter.Status.ACTIVE,
            )
            .select_related("supply_object")
            .order_by("serial_number")
        )

        return JsonResponse(
            {
                "ok": True,
                "role": request.user.role,
                "consumer": {
                    "full_name": consumer.full_name,
                    "account_number": consumer.account_number,
                    "address": consumer.address,
                    "phone": consumer.phone,
                    "contract_number": consumer.contract_number,
                },
                "meters": [
                    {
                        "id": meter.pk,
                        "serial_number": meter.serial_number,
                        "model_name": meter.model_name,
                    }
                    for meter in meters
                ],
                "invoices": [
                    {
                        "id": invoice.pk,
                        "period": invoice.billing_period,
                        "amount": str(invoice.total_amount),
                        "status": invoice.get_status_display(),
                        "due_date": invoice.due_date.isoformat(),
                    }
                    for invoice in invoices
                ],
                "readings": [
                    {
                        "id": reading.pk,
                        "date": reading.reading_date.isoformat(),
                        "value": str(reading.value),
                        "meter": reading.meter.serial_number if reading.meter else "—",
                        "status": reading.get_status_display(),
                    }
                    for reading in readings
                ],
            }
        )

    if request.user.is_employee:
        return JsonResponse(
            {
                "ok": True,
                "role": request.user.role,
                "employee": {
                    "username": request.user.username,
                    "active_consumers": Consumer.objects.filter(is_active=True).count(),
                    "pending_readings": get_readings_pending_review().count(),
                    "unpaid_invoices": Invoice.objects.filter(
                        status__in=[
                            Invoice.Status.DRAFT,
                            Invoice.Status.ISSUED,
                            Invoice.Status.PARTIALLY_PAID,
                            Invoice.Status.OVERDUE,
                        ]
                    ).count(),
                },
            }
        )

    return _error("Для пользователя не назначена поддерживаемая роль.", status=403)


@require_POST
def desktop_submit_reading(request: HttpRequest) -> JsonResponse:
    if not request.user.is_authenticated:
        return _error("Требуется авторизация.", status=401)
    if not request.user.is_consumer:
        return _error("Передавать показания может только потребитель.", status=403)

    consumer = Consumer.objects.filter(user=request.user, is_active=True).first()
    if consumer is None:
        return _error("Лицевой счёт потребителя не найден.", status=404)

    try:
        payload = _read_json(request)
        meter_id = int(payload.get("meter_id"))
        reading_date = date.fromisoformat(str(payload.get("reading_date", "")))
        value = Decimal(str(payload.get("value", "")).replace(",", "."))
    except (TypeError, ValueError, InvalidOperation, ValidationError):
        return _error("Укажите прибор, дату и корректное неотрицательное показание.")

    if value < Decimal("0"):
        return _error("Показание не может быть отрицательным.")

    meter = Meter.objects.filter(
        pk=meter_id,
        supply_object__consumer=consumer,
        status=Meter.Status.ACTIVE,
    ).first()
    if meter is None:
        return _error("Выбранный прибор учёта не найден.", status=404)

    try:
        reading = submit_manual_reading(
            consumer=consumer,
            meter=meter,
            reading_date=reading_date,
            value=value,
            entered_by=request.user,
        )
    except ValidationError as error:
        return _error(error.message)

    return JsonResponse(
        {
            "ok": True,
            "reading": {
                "id": reading.pk,
                "date": reading.reading_date.isoformat(),
                "value": str(reading.value),
                "status": reading.get_status_display(),
            },
        },
        status=201,
    )
