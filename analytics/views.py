from __future__ import annotations

import csv

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .forms import EnergyBalanceForm, PeriodForm
from .models import EnergyBalance
from .services import (
    create_energy_balance,
    get_consumption_report,
    get_dashboard_summary,
    get_payment_report,
)


def is_employee(user) -> bool:
    return user.is_authenticated and user.is_employee


@login_required
@user_passes_test(is_employee)
def analytics_dashboard(request: HttpRequest) -> HttpResponse:
    summary = get_dashboard_summary()
    balances = EnergyBalance.objects.all()[:5]
    return render(
        request,
        "analytics/dashboard.html",
        {"summary": summary, "balances": balances, "title": "Аналитика"},
    )


@login_required
@user_passes_test(is_employee)
def consumption_report_view(request: HttpRequest) -> HttpResponse:
    form = PeriodForm(request.GET or None)
    report = None
    if form.is_valid():
        report = get_consumption_report(
            date_from=form.cleaned_data["date_from"],
            date_to=form.cleaned_data["date_to"],
        )
    return render(request, "analytics/consumption_report.html", {"form": form, "report": report, "title": "Отчёт по потреблению"})


@login_required
@user_passes_test(is_employee)
def payment_report_view(request: HttpRequest) -> HttpResponse:
    form = PeriodForm(request.GET or None)
    report = None
    if form.is_valid():
        report = get_payment_report(
            date_from=form.cleaned_data["date_from"],
            date_to=form.cleaned_data["date_to"],
        )
    return render(request, "analytics/payment_report.html", {"form": form, "report": report, "title": "Сбор платежей"})


@login_required
@user_passes_test(is_employee)
def energy_balance_create_view(request: HttpRequest) -> HttpResponse:
    form = EnergyBalanceForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        create_energy_balance(
            date_from=form.cleaned_data["date_from"],
            date_to=form.cleaned_data["date_to"],
            supplied_kwh=form.cleaned_data["supplied_kwh"],
        )
        return redirect("analytics_dashboard")
    return render(request, "analytics/energy_balance_form.html", {"form": form, "title": "Энергобаланс"})


@login_required
@user_passes_test(is_employee)
@require_http_methods(["GET", "POST"])
def energy_balance_delete_view(request: HttpRequest, pk: int) -> HttpResponse:
    balance = get_object_or_404(EnergyBalance, pk=pk)
    if request.method == "POST":
        balance.delete()
        messages.success(request, "Расчёт энергобаланса удалён.")
        return redirect("analytics_dashboard")
    return render(request, "analytics/energy_balance_confirm_delete.html", {"balance": balance})


@login_required
@user_passes_test(is_employee)
def consumption_csv_view(request: HttpRequest) -> HttpResponse:
    form = PeriodForm(request.GET)
    if not form.is_valid():
        return HttpResponse("Некорректный период.", status=400)
    report = get_consumption_report(
        date_from=form.cleaned_data["date_from"],
        date_to=form.cleaned_data["date_to"],
    )
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="consumption.csv"'
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Период", "Лицевой счёт", "Потребитель", "Потребление, кВт·ч", "Начислено, руб."])
    for invoice in report["rows"]:
        writer.writerow([
            invoice.billing_period,
            invoice.consumer.account_number,
            invoice.consumer.full_name,
            invoice.consumption_kwh,
            invoice.total_amount,
        ])
    return response
