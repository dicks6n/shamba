from django.urls import path

from . import near, views

urlpatterns = [
    path("land/", views.land_list),
    path("land/<str:key>/", views.land_detail),
    path("produce/", views.produce_list),
    path("produce/<str:key>/", views.produce_order),
    path("produce/<str:key>/done/", views.produce_done),
    path("lorries/", views.lorry_list),
    path("lorries/start/", views.lorry_start),
    path("lorries/trip/new/", near.trip_new),
    path("lorries/trip/<str:key>/close/", near.trip_close),
    path("lorries/truck/<str:key>/here/", near.truck_here),
    path("near/", near.near),
    path("near/me/", near.farmer_me),
    path("lorries/mine/", views.lorry_mine),
    path("lorries/<str:key>/", views.lorry_join),
    path("lorries/<str:key>/owner/", views.lorry_owner),
    path("lorries/<str:key>/done/", views.lorry_done),
    path("transport/", views.transport),
    path("orders/", views.order_find),
    path("map/<str:name>", views.map_file),
    path("orders/<str:key>/", views.order_page),
]
