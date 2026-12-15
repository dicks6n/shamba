from django.urls import path

from . import views

app_name = "pay"

urlpatterns = [
    path("", views.start, name="start"),
    path("callback/", views.callback, name="callback"),
    path("<int:pk>/<str:key>/", views.wait, name="wait"),
    path("<int:pk>/<str:key>/status/", views.status, name="status"),
]
