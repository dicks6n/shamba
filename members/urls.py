from django.urls import path

from . import views

urlpatterns = [
    path("", views.home),
    path("signup/", views.signup),
    path("login/", views.login_view),
    path("logout/", views.logout_view),
    path("password/", views.password),
    path("sell/", views.sell),
    path("sell/<str:what>/", views.sell),
    path("posts/<str:what>/<str:key>/remove/", views.withdraw),
    path("visit/<str:key>/", views.visit),
]
