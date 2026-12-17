from __future__ import annotations

from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .models import Consumer, Meter
from .services import get_confirmed_readings, recognize_photo_reading, submit_manual_reading
from employee.forms import MeterReadingForm, PhotoReadingForm
from integrations.meter_ocr.factory import get_meter_reading_recognizer


def is_employee(user) -> bool:
    return user.is_authenticated and user.is_employee


@login_required
@user_passes_test(is_employee)
def consumer_list(request: HttpRequest) -> HttpResponse:
    search = request.GET.get("q", "").strip()
    consumers = Consumer.objects.select_related("user")
    if search:
        consumers = consumers.filter(
            Q(account_number__icontains=search)
            | Q(full_name__icontains=search)
            | Q(address__icontains=search)
            | Q(contract_number__icontains=search)
            | Q(contracts__number__icontains=search)
            | Q(supply_objects__meters__serial_number__icontains=search)
        ).distinct()
    consumers = consumers.order_by("full_name", "pk")
    return render(request, "consumers/list.html", {"consumers": consumers, "search": search, "title": "Потребители"})


@login_required
@user_passes_test(is_employee)
def consumer_detail(request: HttpRequest, pk: int) -> HttpResponse:
    consumer = get_object_or_404(Consumer, pk=pk)
    readings = get_confirmed_readings(consumer)[:3]
    return render(
        request,
        "consumers/detail.html",
        {"consumer": consumer, "readings": readings, "title": consumer.full_name},
    )


def is_consumer(user) -> bool:
    return user.is_authenticated and user.is_consumer


@login_required
@user_passes_test(is_consumer)
def my_meter_reading_create(request: HttpRequest) -> HttpResponse:
    consumer = get_object_or_404(Consumer, user=request.user)
    meters = Meter.objects.filter(
        supply_object__consumer=consumer,
        status=Meter.Status.ACTIVE,
    )
    form = MeterReadingForm(request.POST or None, meters=meters)
    if request.method == "POST" and form.is_valid():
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
            return redirect("consumer_dashboard")
    return render(
        request,
        "consumers/my_meter_reading_create.html",
        {"form": form, "consumer": consumer, "title": "Передать показание"},
    )


@login_required
@user_passes_test(is_consumer)
def my_photo_reading_create(request: HttpRequest) -> HttpResponse:
    consumer = get_object_or_404(Consumer, user=request.user)
    meters = Meter.objects.filter(
        supply_object__consumer=consumer,
        status=Meter.Status.ACTIVE,
    )
    if request.method == "POST":
        form = PhotoReadingForm(request.POST, request.FILES, meters=meters)
    else:
        form = PhotoReadingForm(meters=meters)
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
            form.add_error(None, error)
    return render(
        request,
        "consumers/my_photo_reading_create.html",
        {
            "form": form,
            "consumer": consumer,
            "result": result,
            "title": "Передать показание по фотографии",
        },
    )
