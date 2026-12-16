"""Sacco records: members, savings (deposits and withdrawals), sales and loans."""
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.utils import timezone


class Member(models.Model):
    STATUS = [("pending", "Waiting for joining fee"), ("active", "Active"), ("suspended", "Suspended")]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sacco")
    number = models.CharField(max_length=12, unique=True)
    id_number = models.CharField("ID number", max_length=20, blank=True)
    kin = models.CharField("Next of kin", max_length=120, blank=True)
    kin_phone = models.CharField("Next of kin phone", max_length=20, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="active")
    joined = models.DateTimeField(default=timezone.now)
    pin = models.CharField("Transaction PIN (hashed)", max_length=128, blank=True)

    class Meta:
        ordering = ["number"]

    def __str__(self):
        return f"{self.number} {self.user.get_full_name() or self.user.username}"

    @property
    def name(self):
        return self.user.get_full_name() or self.user.username

    @property
    def phone(self):
        u = self.user.username
        return "0" + u[3:] if u.startswith("254") else u

    def savings(self):
        """Money in the member's savings: deposits less withdrawals (requests on hold count as taken)."""
        e = self.entries.exclude(status="rejected")
        dep = e.filter(kind__in=Entry.PLUS, status="done").aggregate(s=Sum("amount"))["s"] or 0
        out = e.exclude(kind__in=Entry.PLUS).aggregate(s=Sum("amount"))["s"] or 0
        return dep - out

    def set_pin(self, raw):
        from django.contrib.auth.hashers import make_password
        self.pin = make_password(raw)
        self.save(update_fields=["pin"])

    def check_pin(self, raw):
        from django.contrib.auth.hashers import check_password
        return bool(self.pin) and check_password(raw or "", self.pin)

    def sales_since(self, days):
        since = timezone.localdate() - timedelta(days=days)
        return self.sales.filter(date__gte=since).aggregate(s=Sum("amount"))["s"] or 0

    def months(self):
        return max(0, (timezone.now() - self.joined).days // 30)


class Entry(models.Model):
    """One movement in a member's account."""
    KINDS = [("deposit", "Deposit"), ("withdrawal", "Withdrawal to M-Pesa"), ("transfer_in", "Money received"),
             ("transfer_out", "Money sent"), ("card", "Card payment"), ("refund", "Refund"),
             ("sale_in", "Payment for a sale")]
    PLUS = ("deposit", "transfer_in", "refund", "sale_in")
    STATUS = [("done", "Done"), ("pending", "Waiting for the team"), ("rejected", "Rejected")]
    VIA = [("mpesa", "M-Pesa Pay now"), ("team", "Recorded by the team")]
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="entries")
    kind = models.CharField(max_length=12, choices=KINDS)
    amount = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=STATUS, default="done")
    via = models.CharField(max_length=8, choices=VIA, default="team")
    receipt = models.CharField("M-Pesa or bank code", max_length=30, blank=True)
    payment = models.OneToOneField("pay.Payment", null=True, blank=True, on_delete=models.SET_NULL)
    note = models.CharField(max_length=200, blank=True)
    by = models.CharField(max_length=150, blank=True)
    card = models.ForeignKey("Card", null=True, blank=True, on_delete=models.SET_NULL, related_name="entries")
    other = models.CharField("From or to", max_length=150, blank=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created", "-pk"]

    @property
    def plus(self):
        return self.kind in self.PLUS


class Card(models.Model):
    """A virtual Shamba Pay card. It spends the member's Sacco balance on this site
    (closed loop): it is not a Visa or Mastercard."""
    STATUS = [("active", "Active"), ("frozen", "Frozen"), ("cancelled", "Cancelled")]
    COLOURS = [("black", "Black"), ("green", "Green"), ("gold", "Gold"), ("red", "Red")]
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="cards")
    number = models.CharField(max_length=16, unique=True)
    cvv = models.CharField(max_length=3)
    expiry = models.DateField()
    label = models.CharField(max_length=40, default="My card")
    colour = models.CharField(max_length=10, choices=COLOURS, default="black")
    daily_limit = models.PositiveIntegerField(default=20000)
    status = models.CharField(max_length=10, choices=STATUS, default="active")
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created"]

    @property
    def last4(self):
        return self.number[-4:]

    @property
    def masked(self):
        return "•••• •••• •••• " + self.last4

    @property
    def spaced(self):
        return " ".join(self.number[i:i + 4] for i in range(0, 16, 4))

    def spent_today(self):
        start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        return self.entries.filter(kind="card", created__gte=start).exclude(status="rejected") \
            .aggregate(s=Sum("amount"))["s"] or 0


class Sale(models.Model):
    """A sale the member made through the site. Land, produce and materials sales are recorded
    automatically when the team marks them sold or delivered; the team can add others."""
    SOURCES = [("land", "Land"), ("produce", "Farm produce"), ("materials", "Building materials"),
               ("team", "Recorded by the team")]
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="sales")
    source = models.CharField(max_length=10, choices=SOURCES)
    key = models.CharField(max_length=60, unique=True)
    title = models.CharField(max_length=200)
    amount = models.PositiveIntegerField()
    date = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["-date", "-pk"]


class Loan(models.Model):
    STATUS = [("applied", "Applied, waiting for review"), ("approved", "Approved, waiting to be sent"),
              ("disbursed", "Running"), ("repaid", "Fully repaid"), ("rejected", "Not approved"),
              ("cancelled", "Cancelled")]
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="loans")
    amount = models.PositiveIntegerField()
    months = models.PositiveSmallIntegerField()
    rate = models.DecimalField("Interest, % a month (flat)", max_digits=5, decimal_places=2)
    purpose = models.CharField(max_length=200)
    status = models.CharField(max_length=10, choices=STATUS, default="applied")
    score = models.PositiveSmallIntegerField(default=0)
    limit = models.PositiveIntegerField(default=0)
    applied = models.DateTimeField(default=timezone.now)
    decided = models.DateTimeField(null=True, blank=True)
    decided_by = models.CharField(max_length=150, blank=True)
    disbursed = models.DateField(null=True, blank=True)
    disbursed_ref = models.CharField(max_length=30, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-applied"]

    @property
    def interest(self):
        return int(round(self.amount * float(self.rate) / 100 * self.months))

    @property
    def total(self):
        return self.amount + self.interest

    @property
    def monthly(self):
        return -(-self.total // max(1, self.months))

    def paid(self):
        return self.repayments.aggregate(s=Sum("amount"))["s"] or 0

    def balance(self):
        return max(0, self.total - self.paid()) if self.status == "disbursed" else 0

    @property
    def due(self):
        if not self.disbursed:
            return None
        return self.disbursed + timedelta(days=30 * self.months)

    def overdue(self):
        return self.status == "disbursed" and self.due and self.due < timezone.localdate() and self.balance() > 0


class Repayment(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="repayments")
    amount = models.PositiveIntegerField()
    receipt = models.CharField(max_length=30, blank=True)
    payment = models.OneToOneField("pay.Payment", null=True, blank=True, on_delete=models.SET_NULL)
    by = models.CharField(max_length=150, blank=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created"]
