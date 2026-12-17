from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.http import HttpResponse
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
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
    width, height = A4
    navy = colors.HexColor("#17212b")
    blue = colors.HexColor("#0d6efd")
    light_blue = colors.HexColor("#eaf3ff")
    gray = colors.HexColor("#5f6b76")
    border = colors.HexColor("#cbd5df")

    def money(value: Decimal) -> str:
        return f"{value:,.2f}".replace(",", " ").replace(".", ",") + " ₽"

    def number(value: Decimal) -> str:
        return f"{value:,.3f}".replace(",", " ").replace(".", ",")

    def text(value: str, x: float, y: float, size: float = 10, color=colors.black, bold=False):
        pdf.setFillColor(color)
        pdf.setFont(font, size)
        pdf.drawString(x, y, str(value))

    def box(x: float, y: float, box_width: float, box_height: float, fill=colors.white, stroke=border):
        pdf.setFillColor(fill)
        pdf.setStrokeColor(stroke)
        pdf.roundRect(x, y, box_width, box_height, 7, fill=1, stroke=1)

    margin = 42
    content_width = width - margin * 2
    pdf.setFillColor(navy)
    pdf.rect(0, height - 86, width, 86, fill=1, stroke=0)
    text("EnergoCheck", margin, height - 43, 22, colors.white, True)
    text("СЧЁТ НА ОПЛАТУ", width - margin - 150, height - 38, 13, colors.white, True)
    text(f"№ {invoice.pk} · {invoice.billing_period}", width - margin - 150, height - 59, 10, colors.HexColor("#c8d6e5"))

    y = height - 125
    box(margin, y - 72, content_width, 72, fill=colors.HexColor("#f8fafc"))
    text("ПОЛУЧАТЕЛЬ", margin + 16, y - 22, 8, gray, True)
    text(invoice.consumer.full_name, margin + 16, y - 40, 12, navy, True)
    text(f"Лицевой счёт: {invoice.consumer.account_number}", margin + 16, y - 57, 9, gray)
    right_x = margin + content_width / 2 + 12
    text("РЕКВИЗИТЫ СЧЁТА", right_x, y - 22, 8, gray, True)
    contract_number = invoice.contract.number if invoice.contract else invoice.consumer.contract_number
    text(f"Договор: {contract_number}", right_x, y - 40, 10, navy)
    text(f"Оплатить до: {invoice.due_date:%d.%m.%Y}", right_x, y - 57, 10, navy)

    y -= 103
    text("РАСЧЁТ ЗА ЭЛЕКТРОЭНЕРГИЮ", margin, y, 12, navy, True)
    y -= 18
    row_height = 28
    columns = [
        ("Прибор учёта", 132), ("Предыдущее", 83), ("Текущее", 83),
        ("Расход", 75), ("Тариф", 75), ("Сумма", content_width - 448),
    ]
    x = margin
    pdf.setFillColor(navy)
    pdf.rect(margin, y - row_height + 5, content_width, row_height, fill=1, stroke=0)
    for label, column_width in columns:
        text(label, x + 7, y - 13, 8, colors.white, True)
        x += column_width
    y -= row_height
    meter = invoice.contract.supply_object.meters.order_by("-status", "-pk").first() if invoice.contract_id else None
    meter_label = meter.serial_number if meter else "Не указан"
    values = [
        meter_label, f"{number(invoice.previous_reading)}", f"{number(invoice.current_reading)}",
        f"{number(invoice.consumption_kwh)}", f"{invoice.tariff_rate} ₽", money(invoice.total_amount),
    ]
    x = margin
    pdf.setFillColor(colors.white)
    pdf.rect(margin, y - row_height + 5, content_width, row_height, fill=1, stroke=0)
    pdf.setStrokeColor(border)
    pdf.rect(margin, y - row_height + 5, content_width, row_height, fill=0, stroke=1)
    for value, (_, column_width) in zip(values, columns, strict=True):
        text(value, x + 7, y - 13, 8, navy)
        x += column_width
    y -= 54
    box(margin, y - 76, content_width, 76, fill=light_blue, stroke=blue)
    text("ИТОГО К ОПЛАТЕ", margin + 16, y - 25, 9, blue, True)
    text(money(balance), margin + 16, y - 54, 22, navy, True)
    right_x = margin + content_width / 2 + 20
    text(f"Начислено: {money(invoice.total_amount)}", right_x, y - 27, 10, navy)
    text(f"Оплачено: {money(paid)}", right_x, y - 46, 10, navy)
    text(f"Период: {invoice.billing_period}", right_x, y - 65, 10, gray)
    y -= 112
    text("Информация о расчёте", margin, y, 11, navy, True)
    text(f"Тариф: {invoice.tariff_name_snapshot or 'Тариф'} · {invoice.tariff_rate} руб./кВт·ч", margin, y - 20, 9, gray)
    text(f"Адрес объекта: {invoice.consumer.address}", margin, y - 37, 9, gray)
    text("Учебная система EnergoCheck. Реальные банковские операции не выполняются.", margin, 48, 8, gray)
    pdf.setStrokeColor(border)
    pdf.line(margin, 65, width - margin, 65)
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
