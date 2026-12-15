from django.contrib import admin

from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("phone", "user", "role", "created")
    list_filter = ("role",)
    search_fields = ("phone", "user__first_name")
