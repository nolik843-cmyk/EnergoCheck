from __future__ import annotations

from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from consumers.models import Consumer

from .forms import (
    ConnectionApplicationForm,
    ConnectionReviewForm,
    NetworkObjectForm,
    RepairForm,
)
from .models import ConnectionApplication, NetworkObject, Repair
from .services import create_connection_application, update_repair_status


def is_employee(user) -> bool:
    return user.is_authenticated and user.is_employee


def is_consumer(user) -> bool:
    return user.is_authenticated and user.is_consumer


@login_required
@user_passes_test(is_employee)
def operations_dashboard(request: HttpRequest) -> HttpResponse:
    repairs = Repair.objects.select_related("network_object").all()
    applications = ConnectionApplication.objects.select_related("consumer").all()
    return render(
        request,
        "operations/dashboard.html",
        {
            "repairs": repairs,
            "network_objects": NetworkObject.objects.all(),
            "applications": applications,
            "title": "Эксплуатация сети",
        },
    )


@login_required
@user_passes_test(is_employee)
def network_object_create(request: HttpRequest) -> HttpResponse:
    form = NetworkObjectForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("operations_dashboard")
    return render(request, "operations/entity_form.html", {"form": form, "title": "Новый объект сети"})


@login_required
@user_passes_test(is_employee)
def repair_create(request: HttpRequest) -> HttpResponse:
    form = RepairForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("operations_dashboard")
    return render(request, "operations/entity_form.html", {"form": form, "title": "Новый ремонт"})


@login_required
@user_passes_test(is_employee)
def repair_status_update(request: HttpRequest, pk: int) -> HttpResponse:
    repair = get_object_or_404(Repair, pk=pk)
    if request.method == "POST":
        status = request.POST.get("status")
        if status in Repair.Status.values:
            update_repair_status(repair=repair, status=status)
    return redirect("operations_dashboard")


@login_required
@user_passes_test(is_consumer)
def my_connection_applications(request: HttpRequest) -> HttpResponse:
    consumer = get_object_or_404(Consumer, user=request.user)
    applications = consumer.connection_applications.all()
    return render(
        request,
        "operations/my_applications.html",
        {"consumer": consumer, "applications": applications, "title": "Мои заявки"},
    )


@login_required
@user_passes_test(is_consumer)
def connection_application_create(request: HttpRequest) -> HttpResponse:
    consumer = get_object_or_404(Consumer, user=request.user)
    form = ConnectionApplicationForm(
        request.POST or None,
        initial={"address": consumer.address},
    )
    if request.method == "POST" and form.is_valid():
        create_connection_application(
            consumer=consumer,
            requested_power_kw=form.cleaned_data["requested_power_kw"],
            address=form.cleaned_data["address"],
            notes=form.cleaned_data["notes"],
        )
        return redirect("my_connection_applications")
    return render(
        request,
        "operations/connection_application_form.html",
        {"form": form, "consumer": consumer, "title": "Заявка на технологическое присоединение"},
    )


@login_required
@user_passes_test(is_employee)
def connection_application_review(request: HttpRequest, pk: int) -> HttpResponse:
    application = get_object_or_404(ConnectionApplication, pk=pk)
    form = ConnectionReviewForm(request.POST or None, instance=application)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("operations_dashboard")
    return render(
        request,
        "operations/connection_review.html",
        {"form": form, "application": application, "title": f"Заявка №{application.pk}"},
    )


@login_required
@user_passes_test(is_employee)
def network_object_edit(request: HttpRequest, pk: int) -> HttpResponse:
    obj = get_object_or_404(NetworkObject, pk=pk)
    form = NetworkObjectForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("operations_dashboard")
    return render(request, "operations/entity_form.html", {"form": form, "title": "Изменить объект сети"})


@login_required
@user_passes_test(is_employee)
def repair_edit(request: HttpRequest, pk: int) -> HttpResponse:
    repair = get_object_or_404(Repair, pk=pk)
    form = RepairForm(request.POST or None, instance=repair)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("operations_dashboard")
    return render(request, "operations/entity_form.html", {"form": form, "title": "Изменить ремонт"})
