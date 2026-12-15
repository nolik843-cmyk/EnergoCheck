from django.urls import path

from .views import (
    billing_dashboard,
    invoice_create_view,
    invoice_generate_view,
    invoice_pdf_view,
    payment_create_view,
    reconciliation_pdf_view,
    reconciliation_request_view,
    tariff_create_view,
    tariff_edit_view,
)

urlpatterns = [
    path("", billing_dashboard, name="billing_dashboard"),
    path("invoice/create/", invoice_create_view, name="invoice_create"),
    path("invoice/generate/", invoice_generate_view, name="invoice_generate"),
    path("invoice/<int:invoice_id>/pdf/", invoice_pdf_view, name="invoice_pdf"),
    path("reconciliation/<int:consumer_id>/", reconciliation_request_view, name="reconciliation_request"),
    path("reconciliation/<int:consumer_id>/pdf/", reconciliation_pdf_view, name="reconciliation_pdf"),
    path("tariffs/create/", tariff_create_view, name="tariff_create"),
    path("tariffs/<int:pk>/edit/", tariff_edit_view, name="tariff_edit"),
    path("<int:invoice_id>/payment/create/", payment_create_view, name="payment_create"),
]
