from django.urls import path
from .history import consumer_reading_history, meter_history, meter_search, reading_photo, supply_history

from .views import consumer_detail, consumer_list, my_meter_reading_create, my_photo_reading_create

urlpatterns = [
    path("meters/", meter_search, name="meter_search"),
    path("meters/<int:pk>/history/", meter_history, name="meter_history"),
    path("objects/<int:pk>/history/", supply_history, name="supply_history"),
    path("readings/<int:pk>/photo/", reading_photo, name="reading_photo"),
    path("me/readings/create/", my_meter_reading_create, name="my_meter_reading_create"),
    path("me/readings/photo/", my_photo_reading_create, name="my_photo_reading_create"),
    path("", consumer_list, name="consumer_list"),
    path("<int:pk>/readings/", consumer_reading_history, name="consumer_reading_history"),
    path("<int:pk>/", consumer_detail, name="consumer_detail"),
]
