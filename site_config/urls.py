from django.conf import settings
from django.contrib import admin
from django.shortcuts import redirect
from django.urls import include, path


def home(request):
    """The land site itself lives on claude.ai (its listings and photos are stored there)."""
    return redirect(settings.PAY_RETURN_URL)


urlpatterns = [
    path("admin/", admin.site.urls),
    path("pay/", include("pay.urls")),
    path("", home),
]
