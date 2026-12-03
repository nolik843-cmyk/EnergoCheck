from django.urls import path

from .views import consumer_detail, consumer_list, my_meter_reading_create, my_photo_reading_create

urlpatterns = [
    path("me/readings/create/", my_meter_reading_create, name="my_meter_reading_create"),
    path("me/readings/photo/", my_photo_reading_create, name="my_photo_reading_create"),
    path("", consumer_list, name="consumer_list"),
    path("<int:pk>/", consumer_detail, name="consumer_detail"),
]
