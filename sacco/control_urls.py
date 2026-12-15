from django.urls import path

from . import control

urlpatterns = [
    path("", control.overview),
    path("m/<int:pk>/", control.member),
    path("loan/<int:pk>/", control.loan_do),
    path("entry/<int:pk>/", control.entry_do),
]
