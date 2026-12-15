from __future__ import annotations

from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from consumers.models import Consumer

from .forms import InvoiceCreateForm, InvoiceGenerationForm, PaymentCreateForm, ReconciliationForm, TariffForm
from .models import Invoice, Tariff
from .documents import build_invoice_pdf, build_reconciliation_pdf
from .services import (
    create_invoice_for_consumer,
    generate_invoice,
    get_invoice_balance,
    get_reconciliation_summary,
    register_demo_payment,
)


def is_employee(user) -> bool:
    return user.is_authenticated and user.is_employee


def can_pay_invoice(user, invoice: Invoice) -> bool:
    return user.is_employee or invoice.consumer.user_id == user.id


@login_required
@user_passes_test(is_employee)
def billing_dashboard(request: HttpRequest) -> HttpResponse:
    invoices = Invoice.objects.select_related("consumer").all()
    return render(request, "billing/dashboard.html", {"invoices": invoices, "tariffs": Tariff.objects.all(), "title": "Биллинг"})


@login_required
@user_passes_test(is_employee)
def invoice_create_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = InvoiceCreateForm(request.POST)
        if form.is_valid():
            try:
                invoice = create_invoice_for_consumer(
                    consumer=form.cleaned_data["consumer"],
                    billing_period=form.cleaned_data["billing_period"],
                    previous_reading=form.cleaned_data["previous_reading"],
                    current_reading=form.cleaned_data["current_reading"],
                    due_date=form.cleaned_data["due_date"],
                    tariff_rate=form.cleaned_data["consumer"].tariff_rate,
                    contract=form.cleaned_data["contract"],
                )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return redirect("invoice_pdf", invoice_id=invoice.pk)
    else:
        form = InvoiceCreateForm()

    return render(request, "billing/invoice_create.html", {"form": form, "title": "Создать счёт"})


@login_required
def payment_create_view(request: HttpRequest, invoice_id: int) -> HttpResponse:
    invoice = get_object_or_404(Invoice, pk=invoice_id)
    if not can_pay_invoice(request.user, invoice):
        return redirect("consumer_dashboard")

    if request.method == "POST":
        form = PaymentCreateForm(request.POST)
        if form.is_valid():
            try:
                register_demo_payment(
                    invoice_id=invoice.pk,
                    amount=form.cleaned_data["amount"],
                    user=request.user,
                )
            except ValidationError as error:
                form.add_error("amount", error.message)
            else:
                return redirect(
                    "consumer_dashboard" if request.user.is_consumer else "billing_dashboard"
                )
    else:
        form = PaymentCreateForm(initial={"amount": get_invoice_balance(invoice)})

    return render(
        request,
        "billing/payment_create.html",
        {
            "form": form,
            "invoice": invoice,
            "title": "Оплата счёта",
            "demo_payment": True,
        },
    )


@login_required
@user_passes_test(is_employee)
def tariff_create_view(request: HttpRequest) -> HttpResponse:
    form = TariffForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("billing_dashboard")
    return render(request, "billing/tariff_create.html", {"form": form, "title": "Новый тариф"})


@login_required
@user_passes_test(is_employee)
def invoice_generate_view(request: HttpRequest) -> HttpResponse:
    form = InvoiceGenerationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            invoice = generate_invoice(
                contract=form.cleaned_data["contract"],
                period_start=form.cleaned_data["period_start"],
                period_end=form.cleaned_data["period_end"],
                due_date=form.cleaned_data["due_date"],
                tariff=form.cleaned_data["tariff"],
            )
        except ValidationError as error:
            form.add_error(None, error.message)
        else:
            return redirect("invoice_pdf", invoice_id=invoice.pk)
    return render(request, "billing/invoice_generate.html", {"form": form, "title": "Автоматическое начисление"})


@login_required
def invoice_pdf_view(request: HttpRequest, invoice_id: int) -> HttpResponse:
    invoice = get_object_or_404(
        Invoice.objects.select_related("consumer", "contract"),
        pk=invoice_id,
    )
    if not can_pay_invoice(request.user, invoice):
        raise Http404
    return build_invoice_pdf(invoice)


@login_required
def reconciliation_pdf_view(request: HttpRequest, consumer_id: int) -> HttpResponse:
    consumer = get_object_or_404(Consumer, pk=consumer_id)
    if not request.user.is_employee and consumer.user_id != request.user.id:
        raise Http404
    form = ReconciliationForm(request.GET)
    if not form.is_valid():
        return HttpResponse("Некорректный период сверки.", status=400)
    summary = get_reconciliation_summary(
        consumer=consumer,
        date_from=form.cleaned_data["date_from"],
        date_to=form.cleaned_data["date_to"],
    )
    return build_reconciliation_pdf(
        consumer=consumer,
        date_from=form.cleaned_data["date_from"],
        date_to=form.cleaned_data["date_to"],
        summary=summary,
    )


@login_required
def reconciliation_request_view(request: HttpRequest, consumer_id: int) -> HttpResponse:
    consumer = get_object_or_404(Consumer, pk=consumer_id)
    if not request.user.is_employee and consumer.user_id != request.user.id:
        raise Http404
    form = ReconciliationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        query = urlencode({
            "date_from": form.cleaned_data["date_from"].isoformat(),
            "date_to": form.cleaned_data["date_to"].isoformat(),
        })
        return redirect(f"{reverse('reconciliation_pdf', kwargs={'consumer_id': consumer.pk})}?{query}")
    return render(
        request,
        "billing/reconciliation.html",
        {"form": form, "consumer": consumer, "title": "Акт сверки"},
    )


@login_required
@user_passes_test(is_employee)
def tariff_edit_view(request: HttpRequest, pk: int) -> HttpResponse:
    tariff = get_object_or_404(Tariff, pk=pk)
    form = TariffForm(request.POST or None, instance=tariff)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("billing_dashboard")
    return render(request, "billing/tariff_create.html", {"form": form, "title": "Изменить тариф"})
