from django.urls import path

from . import views

urlpatterns = [
    path("", views.home),
    path("join/", views.join),
    path("save/", views.action, {"what": "save"}),
    path("send/", views.action, {"what": "send"}),
    path("withdraw/", views.action, {"what": "withdraw"}),
    path("loan/", views.action, {"what": "loan"}),
    path("pin/", views.action, {"what": "pin"}),
    path("cards/", views.cards),
    path("cards/<int:pk>/", views.card_do),
    path("statement/", views.statement),
    path("loan/<int:pk>/repay/", views.repay),
    path("loan/<int:pk>/cancel/", views.cancel),
]
