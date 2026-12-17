from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Prospection — administration"
admin.site.site_title = "Prospection"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("crm.urls")),
]
