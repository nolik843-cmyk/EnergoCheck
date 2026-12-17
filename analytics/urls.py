from django.urls import path

from .views import (
    analytics_dashboard,
    consumption_csv_view,
    consumption_report_view,
    energy_balance_create_view,
    energy_balance_delete_view,
    payment_report_view,
)

urlpatterns = [
    path("", analytics_dashboard, name="analytics_dashboard"),
    path("consumption/", consumption_report_view, name="consumption_report"),
    path("consumption.csv", consumption_csv_view, name="consumption_csv"),
    path("payments/", payment_report_view, name="payment_report"),
    path("balance/create/", energy_balance_create_view, name="energy_balance_create"),
    path("balance/<int:pk>/delete/", energy_balance_delete_view, name="energy_balance_delete"),
]
