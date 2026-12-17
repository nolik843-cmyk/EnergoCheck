from django.urls import path

from .views import (
    connection_application_create,
    connection_application_review,
    my_connection_applications,
    network_object_create,
    network_object_edit,
    operations_dashboard,
    repair_create,
    repair_edit,
    repair_status_update,
)

urlpatterns = [
    path("", operations_dashboard, name="operations_dashboard"),
    path("network-objects/create/", network_object_create, name="network_object_create"),
    path("repairs/create/", repair_create, name="repair_create"),
    path("network-objects/<int:pk>/edit/", network_object_edit, name="network_object_edit"),
    path("repairs/<int:pk>/edit/", repair_edit, name="repair_edit"),
    path("repairs/<int:pk>/status/", repair_status_update, name="repair_status_update"),
    path("connections/my/", my_connection_applications, name="my_connection_applications"),
    path("connections/create/", connection_application_create, name="connection_application_create"),
    path("connections/<int:pk>/review/", connection_application_review, name="connection_application_review"),
]
