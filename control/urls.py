from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard),
    path("login/", views.TeamLogin.as_view()),
    path("logout/", LogoutView.as_view(next_page="/control/login/")),
    path("orders/", views.orders),
    path("visits/", views.orders, {"visits": True}),
    path("payments/", views.payments),
    path("site/", views.site),
    path("team/", views.team),
    path("members/", views.members),
    path("<str:section>/", views.section_list),
    path("<str:section>/new/", views.edit),
    path("<str:section>/<str:key>/", views.edit),
    path("<str:section>/<str:key>/do/", views.act),
]
