from django.db import models


class Payment(models.Model):
    """A one-off M-Pesa payment started from an outside page (the land site),
    e.g. a site viewing fee or a posting subscription."""

    STATUS = [("PENDING", "Waiting for PIN"), ("PAID", "Paid"), ("FAILED", "Failed")]

    reference = models.CharField(max_length=40, help_text="Reference from the land site, e.g. VISIT-S034-AB12C")
    purpose = models.CharField(max_length=60, blank=True)
    amount = models.PositiveIntegerField()
    phone = models.CharField(max_length=15)
    ip = models.GenericIPAddressField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="PENDING")
    checkout_request_id = models.CharField(max_length=80, blank=True, db_index=True)
    receipt = models.CharField("M-Pesa code", max_length=20, blank=True, db_index=True)
    paid_amount = models.PositiveIntegerField(null=True, blank=True)
    result_desc = models.CharField(max_length=255, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.reference} · KES {self.amount} · {self.get_status_display()}"

    @property
    def account_ref(self):
        """M-Pesa AccountReference (max 12 characters)."""
        return f"LND{self.pk}"[:12]
