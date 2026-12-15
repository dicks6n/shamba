from django.contrib import admin

from .models import Asset, Doc


@admin.register(Doc)
class DocAdmin(admin.ModelAdmin):
    list_display = ("coll", "key", "__str__", "updated")
    list_filter = ("coll",)
    search_fields = ("key", "data")


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ("key", "content_type", "created")
