from django.contrib import admin

from .models import ConnectionApplication, NetworkObject, Repair

admin.site.register(NetworkObject)
admin.site.register(Repair)
admin.site.register(ConnectionApplication)
