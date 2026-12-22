from django.contrib import admin
from django.urls import include, path

admin.site.site_header = admin.site.site_title = "Shamba Yetu Lands team"
admin.site.site_url = "/"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("pay/", include("pay.urls")),
    path("control/sacco/", include("sacco.control_urls")),
    path("control/", include("control.urls")),
    path("materials/", include("materials.urls")),
    path("sacco/", include("sacco.urls")),
    path("", include("market.urls")),
    path("account/", include("members.urls")),
    path("", include("store.urls")),
]
