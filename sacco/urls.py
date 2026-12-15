from django.urls import path

from . import views

urlpatterns = [
    path("", views.home),
    path("join/", views.join),
    path("save/", views.save),
    path("withdraw/", views.withdraw),
    path("loan/", views.apply),
    path("loan/<int:pk>/repay/", views.repay),
    path("loan/<int:pk>/cancel/", views.cancel),
]
