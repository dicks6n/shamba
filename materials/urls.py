from django.urls import path

from . import views

urlpatterns = [
    path("", views.browse),
    path("<str:key>/", views.detail),
]
