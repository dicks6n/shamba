from django.db import models


class Doc(models.Model):
    """One document of the land site (a listing, produce, lorry, order, transporter or the site details)."""

    coll = models.CharField("collection", max_length=40, db_index=True)
    key = models.CharField("id", max_length=64)
    data = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("coll", "key")]
        ordering = ["coll", "key"]
        verbose_name = "document"

    def __str__(self):
        d = self.data or {}
        return f"{self.coll}/{self.key} · {d.get('title') or d.get('crop') or d.get('name') or ''}"


class Asset(models.Model):
    """An uploaded photo or logo, served at /_blob/<key>."""

    key = models.CharField(max_length=40, unique=True)
    file = models.FileField(upload_to="assets/")
    content_type = models.CharField(max_length=60, default="image/jpeg")
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.key
