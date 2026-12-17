from __future__ import annotations

from base64 import b64encode
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.db import IntegrityError, transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST
from PIL import Image, ImageOps

from consumers.models import (
    Consumer,
    ConsumptionAnomaly,
    Contract,
    Meter,
    MeterReading,
    ReadingCorrection,
    SupplyObject,
)
from consumers.services import (
    create_consumer,
    create_contract,
    create_meter,
    create_supply_object,
    get_readings_pending_review,
    recognize_photo_reading,
    review_meter_reading,
    submit_manual_reading,
)
from employee.anomaly_cards import build_anomaly_card
from employee.forms import (
    AnomalyReadingCorrectionForm,
    ConsumerCreateForm,
    ConsumerAccessForm,
    ConsumerLoginForm,
    ConsumerPasswordForm,
    ContractForm,
    MeterForm,
    MeterReadingForm,
    OCRCheckForm,
    PhotoReadingForm,
    SupplyObjectForm,
)
from employee.reading_corrections import correct_anomalous_reading
from integrations.meter_ocr.factory import get_meter_reading_recognizer
from integrations.meter_ocr.uploads import recognize_upload

User = get_user_model()


def is_employee(user) -> bool:
    return user.is_authenticated and user.is_employee


@login_required
@user_passes_test(is_employee)
def consumer_access_list_view(request: HttpRequest) -> HttpResponse:
    consumers = Consumer.objects.select_related("user").order_by("full_name", "account_number")
    return render(request, "employee/consumer_access_list.html", {"consumers": consumers})


@login_required
@user_passes_test(is_employee)
def consumer_access_create_view(request: HttpRequest, pk: int) -> HttpResponse:
    consumer = get_object_or_404(Consumer, pk=pk)
    if consumer.user_id is not None:
        messages.warning(request, "Для этого лицевого счёта уже есть учётная запись.")
        return redirect("consumer_access_list")

    form = ConsumerAccessForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                consumer = get_object_or_404(Consumer.objects.select_for_update(), pk=pk)
                if consumer.user_id is not None:
                    messages.warning(request, "Для этого лицевого счёта уже есть учётная запись.")
                    return redirect("consumer_access_list")
                consumer.user = form.save()
                consumer.save(update_fields=["user"])
        except IntegrityError:
            if not User.objects.filter(username=form.cleaned_data["username"]).exists():
                raise
            form.add_error("username", "Этот логин уже занят.")
        else:
            messages.success(request, f"Создан доступ для лицевого счёта {consumer.account_number}. Логин: {consumer.user.username}.")
            return redirect("consumer_access_list")

    return render(request, "employee/consumer_access_form.html", {
        "title": "Создать доступ", "consumer": consumer, "form": form,
    })


@login_required
@user_passes_test(is_employee)
def consumer_access_edit_view(request: HttpRequest, pk: int, *, edit_login: bool = False) -> HttpResponse:
    consumer = get_object_or_404(
        Consumer.objects.select_related("user"), pk=pk,
        user__role=User.Role.CONSUMER, user__is_staff=False, user__is_superuser=False,
    )
    data = request.POST if request.method == "POST" else None
    title = "Изменить логин" if edit_login else "Задать новый пароль"
    form = ConsumerLoginForm(data, instance=consumer.user) if edit_login else ConsumerPasswordForm(consumer.user, data)
    current_login = consumer.user.username
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                get_object_or_404(
                    Consumer.objects.select_for_update(), pk=pk, user_id=consumer.user_id,
                )
                user = get_object_or_404(
                    User.objects.select_for_update(), pk=consumer.user_id,
                    role=User.Role.CONSUMER, is_staff=False, is_superuser=False,
                )
                if edit_login:
                    user.username = form.cleaned_data["username"]
                    user.save(update_fields=["username"])
                else:
                    form.user = user
                    form.save()
        except IntegrityError:
            if not edit_login or not User.objects.filter(username=form.cleaned_data["username"]).exists():
                raise
            form.add_error("username", "Этот логин уже занят.")
        else:
            message = f"Новый логин: {user.username}." if edit_login else f"Пароль пользователя {user.username} изменён."
            messages.success(request, message)
            return redirect("consumer_access_list")

    return render(request, "employee/consumer_access_form.html", {
        "title": title, "consumer": consumer, "form": form, "current_login": current_login,
        "changing_password": not edit_login,
    })


@login_required
@user_passes_test(is_employee)
def consumer_create_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = ConsumerCreateForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.cleaned_data.get("user") or form.create_requested_user()
                create_consumer(
                    user=user,
                    account_number=form.cleaned_data["account_number"],
                    full_name=form.cleaned_data["full_name"],
                    address=form.cleaned_data["address"],
                    phone=form.cleaned_data["phone"],
                    contract_number=form.cleaned_data["contract_number"],
                    tariff_rate=form.cleaned_data["tariff_rate"],
                )
            return redirect("consumer_list")
    else:
        form = ConsumerCreateForm()

    return render(
        request,
        "employee/consumer_create.html",
        {"form": form, "title": "Новый потребитель"},
    )


@login_required
@user_passes_test(is_employee)
def meter_reading_create_view(request: HttpRequest, consumer_id: int) -> HttpResponse:
    consumer = get_object_or_404(Consumer, pk=consumer_id)
    meters = Meter.objects.filter(
        supply_object__consumer=consumer,
        status=Meter.Status.ACTIVE,
    )

    if request.method == "POST":
        form = MeterReadingForm(request.POST, meters=meters)
        if form.is_valid():
            try:
                submit_manual_reading(
                    consumer=consumer,
                    reading_date=form.cleaned_data["reading_date"],
                    value=form.cleaned_data["value"],
                    meter=form.cleaned_data["meter"],
                    entered_by=request.user,
                )
            except ValidationError as error:
                form.add_error(None, error.message)
            else:
                return redirect("consumer_detail", pk=consumer.pk)
    else:
        form = MeterReadingForm(meters=meters)

    return render(
        request,
        "employee/meter_reading_create.html",
        {"form": form, "consumer": consumer, "title": "Добавить показание"},
    )


@login_required
@user_passes_test(is_employee)
def meter_reading_review_view(request: HttpRequest) -> HttpResponse:
    readings = get_readings_pending_review()
    return render(
        request,
        "employee/meter_reading_review.html",
        {"readings": readings, "title": "Проверка показаний"},
    )


@login_required
@user_passes_test(is_employee)
def ocr_check_view(request: HttpRequest) -> HttpResponse:
    form = OCRCheckForm(request.POST, request.FILES) if request.method == "POST" else OCRCheckForm()
    context = {"form": form}
    if request.method == "POST" and form.is_valid():
        meter = form.cleaned_data["meter"]
        previous_value = None
        if meter is not None:
            previous = meter.readings.filter(status=MeterReading.Status.CONFIRMED).order_by(
                "-reading_date", "-created_at", "-pk",
            ).first()
            previous_value = previous.value if previous is not None else meter.commissioning_reading
        photo = form.cleaned_data["photo"]
        try:
            result = recognize_upload(
                photo, recognizer=get_meter_reading_recognizer(), previous_value=previous_value,
            )
            with Image.open(photo) as image:
                preview = ImageOps.exif_transpose(image).convert("RGB")
                preview.thumbnail((960, 720))
                output = BytesIO()
                preview.save(output, format="JPEG")
        except (ValidationError, OSError):
            form.add_error("photo", "Не удалось прочитать изображение.")
        else:
            threshold = settings.METER_OCR_CONFIDENCE_THRESHOLD
            confidence = result.confidence
            segment_quality = result.segment_quality
            context.update(
                result=result,
                meter=meter,
                previous_value=previous_value,
                confidence_percent=confidence * 100 if confidence is not None else None,
                segment_quality_percent=segment_quality * 100 if segment_quality is not None else None,
                threshold_percent=threshold * 100,
                automatic=(
                    result.value is not None and not result.requires_review
                    and confidence is not None and confidence >= threshold
                ),
                preview=b64encode(output.getvalue()).decode("ascii"),
            )
    return render(request, "employee/ocr_check.html", context)


@login_required
@user_passes_test(is_employee)
def meter_reading_review_action_view(request: HttpRequest, reading_id: int) -> HttpResponse:
    reading = get_object_or_404(MeterReading, pk=reading_id)
    if request.method == "POST":
        approved = request.POST.get("action") == "approve"
        corrected_value = None
        corrected_raw = request.POST.get("corrected_value", "").strip()
        if approved and corrected_raw:
            try:
                corrected_value = Decimal(corrected_raw.replace(",", "."))
            except InvalidOperation:
                messages.error(request, "Исправленное показание указано в неверном формате.")
                return redirect("meter_reading_review")
        try:
            review_meter_reading(
                reading=reading,
                approved=approved,
                reviewer=request.user,
                comment=request.POST.get("comment", ""),
                corrected_value=corrected_value,
            )
        except ValidationError as error:
            messages.error(request, error.message)
        else:
            messages.success(
                request,
                "Показание подтверждено." if approved else "Показание отклонено.",
            )
    return redirect("meter_reading_review")


@login_required
@user_passes_test(is_employee)
def photo_reading_create_view(request: HttpRequest, consumer_id: int) -> HttpResponse:
    consumer = get_object_or_404(Consumer, pk=consumer_id)
    meters = Meter.objects.filter(supply_object__consumer=consumer, status=Meter.Status.ACTIVE)
    form = PhotoReadingForm(request.POST or None, request.FILES or None, meters=meters)
    result = None
    if request.method == "POST" and form.is_valid():
        try:
            result = recognize_photo_reading(
                consumer=consumer,
                meter=form.cleaned_data["meter"],
                reading_date=form.cleaned_data["reading_date"],
                photo=form.cleaned_data["photo"],
                recognizer=get_meter_reading_recognizer(),
                entered_by=request.user,
            )
        except ValidationError as error:
            form.add_error(None, error.message)
    return render(
        request,
        "employee/photo_reading_create.html",
        {"form": form, "consumer": consumer, "result": result, "title": "Распознавание показания"},
    )


@login_required
@user_passes_test(is_employee)
def anomaly_list_view(request: HttpRequest) -> HttpResponse:
    anomalies = ConsumptionAnomaly.objects.select_related("consumer", "meter", "reading__meter").prefetch_related(
        Prefetch(
            "corrections",
            queryset=ReadingCorrection.objects.select_related("employee").order_by("-pk")[:1],
            to_attr="latest_corrections",
        )
    )
    return render(
        request,
        "employee/anomaly_list.html",
        {"cards": [build_anomaly_card(anomaly) for anomaly in anomalies], "title": "Аномалии потребления",
         "investigation_choices": ConsumptionAnomaly.InvestigationResult.choices},
    )


@login_required
@user_passes_test(is_employee)
@require_POST
def anomaly_correct_reading_view(request: HttpRequest, anomaly_id: int) -> HttpResponse:
    anomaly = get_object_or_404(ConsumptionAnomaly, pk=anomaly_id)
    form = AnomalyReadingCorrectionForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Введите корректное неотрицательное показание и причину исправления (до 1000 знаков).")
    else:
        try:
            correction = correct_anomalous_reading(anomaly=anomaly, employee=request.user, **form.cleaned_data)
        except ValidationError as error:
            messages.error(request, error.message)
        else:
            messages.success(request, "Показание исправлено. Расход и сравнение пересчитаны.")
            if not correction.ml_rechecked:
                messages.warning(request, "Повторная ML-проверка недоступна. На карточке сохранена прежняя оценка.")
    return redirect(f"{reverse('anomaly_list')}#anomaly-{anomaly.pk}")


@login_required
@user_passes_test(is_employee)
def supply_object_create_view(request: HttpRequest) -> HttpResponse:
    form = SupplyObjectForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        create_supply_object(**form.cleaned_data)
        return redirect("employee_dashboard")
    return render(
        request, "employee/entity_create.html", {"form": form, "title": "Новый объект потребления"}
    )


@login_required
@user_passes_test(is_employee)
def contract_create_view(request: HttpRequest) -> HttpResponse:
    form = ContractForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        create_contract(**form.cleaned_data)
        return redirect("employee_dashboard")
    return render(request, "employee/entity_create.html", {"form": form, "title": "Новый договор"})


@login_required
@user_passes_test(is_employee)
def meter_create_view(request: HttpRequest) -> HttpResponse:
    form = MeterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        create_meter(**form.cleaned_data)
        return redirect("employee_dashboard")
    return render(
        request, "employee/entity_create.html", {"form": form, "title": "Новый прибор учета"}
    )


@login_required
@user_passes_test(is_employee)
@transaction.atomic
def consumer_edit_view(request: HttpRequest, pk: int) -> HttpResponse:
    records = Consumer.objects.select_for_update() if request.method == "POST" else Consumer.objects.all()
    consumer = get_object_or_404(records, pk=pk)
    form = ConsumerCreateForm(request.POST or None, instance=consumer)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Изменения сохранены.")
        return redirect("consumer_detail", pk=consumer.pk)
    return render(request, "employee/entity_create.html", {
        "form": form, "title": "Изменить потребителя",
        "back_url": reverse("consumer_detail", args=[pk]), "delete_url": reverse("consumer_delete", args=[pk]),
    })


@login_required
@user_passes_test(is_employee)
@transaction.atomic
def supply_object_edit_view(request: HttpRequest, pk: int) -> HttpResponse:
    records = SupplyObject.objects.select_for_update() if request.method == "POST" else SupplyObject.objects.all()
    obj = get_object_or_404(records, pk=pk)
    form = SupplyObjectForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Изменения сохранены.")
        return redirect("consumer_detail", pk=obj.consumer_id)
    return render(request, "employee/entity_create.html", {
        "form": form, "title": "Изменить объект",
        "back_url": reverse("consumer_detail", args=[obj.consumer_id]),
        "delete_url": reverse("supply_object_delete", args=[pk]),
    })


@login_required
@user_passes_test(is_employee)
@transaction.atomic
def contract_edit_view(request: HttpRequest, pk: int) -> HttpResponse:
    records = Contract.objects.select_for_update() if request.method == "POST" else Contract.objects.all()
    contract = get_object_or_404(records, pk=pk)
    form = ContractForm(request.POST or None, instance=contract)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Изменения сохранены.")
        return redirect("consumer_detail", pk=contract.consumer_id)
    return render(request, "employee/entity_create.html", {
        "form": form, "title": "Изменить договор",
        "back_url": reverse("consumer_detail", args=[contract.consumer_id]),
        "delete_url": reverse("contract_delete", args=[pk]),
    })


@login_required
@user_passes_test(is_employee)
@transaction.atomic
def meter_edit_view(request: HttpRequest, pk: int) -> HttpResponse:
    records = Meter.objects.select_for_update() if request.method == "POST" else Meter.objects.all()
    meter = get_object_or_404(records, pk=pk)
    form = MeterForm(request.POST or None, instance=meter)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Изменения сохранены.")
        return redirect("consumer_detail", pk=meter.supply_object.consumer_id)
    return render(request, "employee/entity_create.html", {
        "form": form, "title": "Изменить прибор",
        "back_url": reverse("consumer_detail", args=[meter.supply_object.consumer_id]),
        "delete_url": reverse("meter_delete", args=[pk]),
    })


_CATALOGUE_DELETE = {
    "consumer": (Consumer, "Удалить потребителя?", (
        ("supply_objects", "объекты потребления"), ("contracts", "договоры"),
        ("meter_readings", "показания"), ("consumption_anomalies", "аномалии"),
        ("invoices", "счета"), ("connection_applications", "заявки на подключение"),
    )),
    "supply_object": (SupplyObject, "Удалить объект потребления?", (
        ("meters", "приборы учёта"), ("contracts", "договоры"),
    )),
    "contract": (Contract, "Удалить договор?", (("invoices", "счета"),)),
    "meter": (Meter, "Удалить прибор учёта?", (
        ("readings", "показания"), ("consumption_anomalies", "аномалии"),
        ("replaced_meters", "связанные замены приборов"),
    )),
}


@login_required
@user_passes_test(is_employee)
@require_http_methods(["GET", "POST"])
def catalogue_delete_view(request: HttpRequest, pk: int, *, kind: str) -> HttpResponse:
    model, title, relations = _CATALOGUE_DELETE[kind]
    obj = get_object_or_404(model, pk=pk)
    if kind == "consumer":
        success_url = reverse("consumer_list")
    else:
        consumer_id = obj.supply_object.consumer_id if kind == "meter" else obj.consumer_id
        success_url = reverse("consumer_detail", args=[consumer_id])

    def dependencies(item):
        labels = [label for relation, label in relations if getattr(item, relation).exists()]
        if kind == "consumer" and item.user_id is not None:
            labels.append("учётная запись")
        return labels

    blocked_by = dependencies(obj)
    if request.method == "POST":
        try:
            with transaction.atomic():
                obj = get_object_or_404(model.objects.select_for_update(), pk=pk)
                blocked_by = dependencies(obj)
                if not blocked_by:
                    obj.delete()
        except IntegrityError:
            blocked_by = ["связанные записи"]
        if not blocked_by:
            messages.success(request, "Запись удалена.")
            return redirect(success_url)
    return render(request, "employee/catalogue_confirm_delete.html", {
        "title": title,
        "obj": obj,
        "blocked_by": blocked_by,
        "cancel_url": reverse(f"{kind}_edit", args=[pk]),
    }, status=409 if request.method == "POST" else 200)


@login_required
@user_passes_test(is_employee)
def anomaly_review_action_view(request: HttpRequest, anomaly_id: int) -> HttpResponse:
    anomaly = get_object_or_404(ConsumptionAnomaly, pk=anomaly_id)
    if request.method == "POST":
        outcome = request.POST.get("outcome", anomaly.investigation_result)
        comment = request.POST.get("comment", "").strip()
        if outcome and (outcome not in ConsumptionAnomaly.InvestigationResult.values or not comment):
            messages.error(request, "Выберите результат проверки и укажите обоснование.")
            return redirect(f"{reverse('anomaly_list')}#anomaly-{anomaly.pk}")
        action = request.POST.get("action")
        if action == "confirm":
            anomaly.status = ConsumptionAnomaly.Status.CONFIRMED
        elif action == "reject":
            anomaly.status = ConsumptionAnomaly.Status.REJECTED
        else:
            anomaly.status = ConsumptionAnomaly.Status.REVIEWING
        anomaly.review_comment = comment
        anomaly.investigation_result = outcome
        anomaly.save(update_fields=["status", "review_comment", "investigation_result"])
        messages.success(request, "Решение по аномалии сохранено.")
    return redirect("anomaly_list")
