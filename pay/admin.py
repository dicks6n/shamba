from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("created", "reference", "purpose", "amount", "phone", "status", "receipt")
    list_filter = ("status", "purpose")
    search_fields = ("reference", "receipt", "phone")
    readonly_fields = [f.name for f in Payment._meta.fields]

    def has_add_permission(self, request):
        return False
