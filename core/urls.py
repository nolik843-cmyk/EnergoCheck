from django.urls import path

from .desktop_api import (
    desktop_csrf,
    desktop_dashboard,
    desktop_login,
    desktop_logout,
    desktop_submit_reading,
)
from .views import consumer_dashboard, employee_dashboard, home

urlpatterns = [
    path("", home, name="home"),
    path("employee/", employee_dashboard, name="employee_dashboard"),
    path("consumer/", consumer_dashboard, name="consumer_dashboard"),
    path("desktop-api/csrf/", desktop_csrf, name="desktop_csrf"),
    path("desktop-api/login/", desktop_login, name="desktop_login"),
    path("desktop-api/logout/", desktop_logout, name="desktop_logout"),
    path("desktop-api/dashboard/", desktop_dashboard, name="desktop_dashboard"),
    path("desktop-api/readings/", desktop_submit_reading, name="desktop_submit_reading"),
]
