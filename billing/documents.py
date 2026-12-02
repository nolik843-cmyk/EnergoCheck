from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.http import HttpResponse
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from consumers.models import Consumer
from .models import Invoice


def _font_name() -> str:
    name = "EnergoUnicode"
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    candidates = [
        os.getenv("PDF_FONT_PATH", ""),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            pdfmetrics.registerFont(TTFont(name, candidate))
            return name
    return "Helvetica"


def _pdf_response(filename: str) -> tuple[HttpResponse, canvas.Canvas, str]:
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    pdf = canvas.Canvas(response, pagesize=A4)
    return response, pdf, _font_name()


def _draw_lines(pdf: canvas.Canvas, font: str, lines: list[str]) -> None:
    width, height = A4
    y = height - 60
    pdf.setFont(font, 15)
    pdf.drawString(50, y, lines[0])
    y -= 32
    pdf.setFont(font, 10)
    for line in lines[1:]:
        pdf.drawString(50, y, line)
        y -= 20
        if y < 60:
            pdf.showPage()
            pdf.setFont(font, 10)
            y = height - 60


def build_invoice_pdf(invoice: Invoice) -> HttpResponse:
    response, pdf, font = _pdf_response(f"invoice-{invoice.pk}.pdf")
    paid = sum(
        (payment.amount for payment in invoice.payments.filter(status="SUCCESS")),
        Decimal("0.00"),
    )
    balance = (invoice.total_amount - paid).quantize(Decimal("0.01"))
    lines = [
        f"Счёт за электроэнергию № {invoice.pk}",
        f"Потребитель: {invoice.consumer.full_name}",
        f"Лицевой счёт: {invoice.consumer.account_number}",
        f"Договор: {invoice.contract.number if invoice.contract else invoice.consumer.contract_number}",
        f"Расчётный период: {invoice.billing_period}",
        f"Предыдущее показание: {invoice.previous_reading} кВт·ч",
        f"Текущее показание: {invoice.current_reading} кВт·ч",
        f"Потребление: {invoice.consumption_kwh} кВт·ч",
        f"Тариф: {invoice.tariff_name_snapshot or 'Тариф'} — {invoice.tariff_rate} руб./кВт·ч",
        f"Начислено: {invoice.total_amount} руб.",
        f"Оплачено: {paid} руб.",
        f"К оплате: {balance} руб.",
        f"Оплатить до: {invoice.due_date:%d.%m.%Y}",
        "Учебная система EnergoCheck. Реальные банковские операции не выполняются.",
    ]
    _draw_lines(pdf, font, lines)
    pdf.save()
    return response


def build_reconciliation_pdf(
    *,
    consumer: Consumer,
    date_from: date,
    date_to: date,
    summary: dict[str, Decimal],
) -> HttpResponse:
    response, pdf, font = _pdf_response(f"reconciliation-{consumer.pk}.pdf")
    lines = [
        "Акт сверки взаиморасчётов",
        f"Потребитель: {consumer.full_name}",
        f"Лицевой счёт: {consumer.account_number}",
        f"Период: {date_from:%d.%m.%Y} — {date_to:%d.%m.%Y}",
        f"Начислено за период: {summary['billed']} руб.",
        f"Оплачено за период: {summary['paid']} руб.",
        f"Сальдо за период: {summary['balance']} руб.",
        "Документ сформирован информационной системой EnergoCheck.",
    ]
    _draw_lines(pdf, font, lines)
    pdf.save()
    return response
