from django.urls import path

from . import views

urlpatterns = [
    path("", views.home),
    path("explore/", views.page),
    path("locations.json", views.locations),
    path("team/", views.team),
    path("_blob/<str:key>", views.blob),
    path("api/me", views.me),
    path("api/assets", views.upload),
    path("api/db/<str:coll>", views.collection),
    path("api/db/<str:coll>/<str:key>", views.document),
]
