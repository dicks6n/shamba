from django.conf import settings
from django.db import models


class Profile(models.Model):
    """A seller, farmer or buyer. They sign in with their phone number (stored as 2547XXXXXXXX)."""

    ROLES = [("buyer", "Buyer"), ("seller", "Land seller"), ("farmer", "Farmer")]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    phone = models.CharField(max_length=15, unique=True)
    role = models.CharField(max_length=10, choices=ROLES, default="buyer")
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.get_full_name() or self.phone} ({self.get_role_display()})"
