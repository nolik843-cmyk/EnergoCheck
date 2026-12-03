from django.urls import path

from .views import consumer_dashboard, employee_dashboard, exception_guide, home

urlpatterns = [
    path("", home, name="home"),
    path("employee/", employee_dashboard, name="employee_dashboard"),
    path("consumer/", consumer_dashboard, name="consumer_dashboard"),
    path("help/exceptions/", exception_guide, name="exception_guide"),
]
