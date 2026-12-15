"""Sacco rules: settings, sales records, the loan score and limit, and M-Pesa payments."""
import secrets
import string
from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from store.models import Doc

from .models import Entry, Loan, Member, Repayment, Sale

# Business details key -> (label, default). The team changes these in /control/site/.
RULES = [
    ("saccoName", "Sacco name (empty = business name + Sacco)", ""),
    ("saccoFee", "Sacco joining fee, KES (0 = free)", 0),
    ("saccoMinSave", "Smallest savings before a loan, KES", 1000),
    ("saccoMinMonths", "Months as a member before a loan", 3),
    ("saccoTimes", "Loan up to this many times savings", 3),
    ("saccoSalesPct", "Plus this % of the last 6 months' sales", 25),
    ("saccoRate", "Loan interest, % a month (flat)", 1.5),
    ("saccoMaxMonths", "Longest loan, months", 12),
    ("saccoMax", "Biggest loan, KES", 500000),
]
MAX_PAY = 150000   # the most one M-Pesa prompt may ask for


def site():
    d = Doc.objects.filter(coll="site", key="info").first()
    return (d.data if d else None) or {}


def _n(v, default):
    try:
        return float(v) if str(v).strip() != "" else default
    except (TypeError, ValueError):
        return default


def rules():
    s = site()
    r = {k: _n(s.get(k), d) for k, _, d in RULES if k != "saccoName"}
    r = {k: (v if k == "saccoRate" else int(v)) for k, v in r.items()}
    r["name"] = (s.get("saccoName") or "").strip() or f"{s.get('name') or 'Shamba Yetu'} Sacco"
    return r


def _code(n=5):
    return "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(n))


@transaction.atomic
def join(user, id_number="", kin="", kin_phone=""):
    last = Member.objects.select_for_update().order_by("-pk").first()
    num = f"SY{(last.pk + 1 if last else 1):05d}"
    while Member.objects.filter(number=num).exists():
        num = f"SY{_code(5)}"
    fee = rules()["saccoFee"]
    return Member.objects.create(user=user, number=num, id_number=id_number[:20], kin=kin[:120],
                                 kin_phone=kin_phone[:20], status="pending" if fee > 0 else "active")


# --- references used on the /pay/ page -------------------------------------------------------
def ref_save(m):
    return f"SAVE-{m.number}-{_code()}"


def ref_join(m):
    return f"JOIN-{m.number}-{_code()}"


def ref_loan(loan):
    return f"LOAN-{loan.pk}-{_code()}"


def allows_any_amount(ref):
    """Savings and loan repayments may be any amount; joining is the joining fee."""
    return ref.startswith(("SAVE-", "LOAN-"))


def join_fee():
    return rules()["saccoFee"]


def purpose(ref):
    return {"SAVE": "Sacco savings", "LOAN": "Loan repayment", "JOIN": "Sacco joining fee"}.get(ref.split("-")[0])


@transaction.atomic
def on_payment(qp):
    """Record a paid M-Pesa payment against the Sacco. Safe to call more than once."""
    parts = qp.reference.split("-")
    if len(parts) < 3 or qp.status != "PAID":
        return
    kind, ident = parts[0], parts[1]
    amount = qp.paid_amount or qp.amount
    if kind in ("SAVE", "JOIN"):
        m = Member.objects.filter(number=ident).first()
        if not m:
            return
        if kind == "JOIN":
            if m.status == "pending":
                m.status = "active"
                m.joined = timezone.now()
                m.save(update_fields=["status", "joined"])
            return
        if not Entry.objects.filter(payment=qp).exists():
            Entry.objects.create(member=m, kind="deposit", amount=amount, via="mpesa", receipt=qp.receipt,
                                 payment=qp, note=f"From {qp.phone}")
    elif kind == "LOAN":
        loan = Loan.objects.filter(pk=ident if ident.isdigit() else 0).first()
        if loan and not Repayment.objects.filter(payment=qp).exists():
            Repayment.objects.create(loan=loan, amount=amount, receipt=qp.receipt, payment=qp, by="M-Pesa")
            settle(loan)


def settle(loan):
    if loan.status == "disbursed" and loan.paid() >= loan.total:
        loan.status = "repaid"
        loan.save(update_fields=["status"])


# --- sales -------------------------------------------------------------------------------------
def _day(ms):
    if not ms:
        return timezone.localdate()
    try:
        return datetime.fromtimestamp((ms or 0) / 1000, tz=timezone.get_current_timezone()).date()
    except (TypeError, ValueError, OSError):
        return timezone.localdate()


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def sync_sales(members=None):
    """Bring the sales records in line with the site: plots sold or leased, produce in delivered
    basket orders, and delivered building-materials orders."""
    members = list(members if members is not None else Member.objects.select_related("user"))
    by_user = {m.user_id: m for m in members}
    if not by_user:
        return
    found = {}   # key -> (member, source, title, amount, date)
    for d in Doc.objects.filter(coll="listings"):
        x = d.data or {}
        m = by_user.get(x.get("owner"))
        if m and x.get("status") in ("sold", "leased"):
            amt = _int(x.get("price"))
            if "per" in str(x.get("basis", "")) and _int(x.get("size")):
                amt *= _int(x.get("size"))
            found[f"land:{d.key}"] = (m, "land", x.get("title") or "Land", amt, _day(x.get("updated") or x.get("created")))
    produce_owner = {d.key: (d.data or {}).get("owner") for d in Doc.objects.filter(coll="produce")}
    for d in Doc.objects.filter(coll="orders"):
        x = d.data or {}
        if x.get("status") != "delivered":
            continue
        if x.get("kind") == "material":
            m = by_user.get(x.get("supplierOwner"))
            if m:
                found[f"materials:{d.key}"] = (m, "materials", f"{x.get('qty')} {x.get('unit', '')} {x.get('title', '')}".strip(),
                                              _int(x.get("total")), _day(x.get("updated") or x.get("created")))
        elif x.get("kind") == "basket":
            for i, it in enumerate(x.get("items") or []):
                m = by_user.get(produce_owner.get(it.get("id")))
                if m:
                    found[f"produce:{d.key}:{i}"] = (m, "produce", f"{it.get('qty')} {it.get('unit', '')} {it.get('crop', '')}".strip(),
                                                    _int(it.get("qty")) * _int(it.get("price")), _day(x.get("updated") or x.get("created")))
    ids = [m.pk for m in members]
    existing = {s.key: s for s in Sale.objects.filter(member_id__in=ids).exclude(source="team")}
    for key, s in existing.items():
        if key not in found:
            s.delete()
    for key, (m, source, title, amount, day) in found.items():
        if amount <= 0:
            continue
        s = existing.get(key)
        if s is None:
            Sale.objects.update_or_create(key=key, defaults=dict(member=m, source=source, title=title[:200],
                                                                 amount=amount, date=day))
        elif (s.amount, s.title, s.member_id) != (amount, title[:200], m.pk):
            s.amount, s.title, s.member = amount, title[:200], m
            s.save()


# --- loan score and limit --------------------------------------------------------------------
def standing(m, r=None):
    """What the member may borrow, and why. Returns a dict for the pages."""
    r = r or rules()
    savings = m.savings()
    sales6 = m.sales_since(182)
    sales_all = m.sales.aggregate(n=Sum("amount"))["n"] or 0
    months = m.months()
    loans = list(m.loans.all())
    running = [ln for ln in loans if ln.status in ("applied", "approved", "disbursed")]
    owed = sum(ln.balance() for ln in loans)
    overdue = any(ln.overdue() for ln in loans)
    repaid = sum(1 for ln in loans if ln.status == "repaid")
    six_months_ago = timezone.now() - timedelta(days=182)
    save_months = len({(e.created.year, e.created.month) for e in
                       m.entries.filter(kind="deposit", status="done", created__gte=six_months_ago)})

    parts = [
        ("Savings", min(30, round(savings / 50000 * 30)), 30, f"KES {savings:,} saved"),
        ("Sales on the site", min(35, round(sales6 / 500000 * 35)), 35, f"KES {sales6:,} in the last 6 months"),
        ("Saving every month", round(save_months / 6 * 10), 10, f"Saved in {save_months} of the last 6 months"),
        ("Time as a member", min(15, round(months / 12 * 15)), 15, f"{months} month{'s' if months != 1 else ''}"),
        ("Loan history", 0 if overdue else 10 if repaid else 5, 10,
         "A loan is overdue" if overdue else f"{repaid} loan{'s' if repaid != 1 else ''} fully repaid" if repaid
         else "No loans yet"),
    ]
    score = sum(p[1] for p in parts)
    grade = "A" if score >= 70 else "B" if score >= 50 else "C" if score >= 30 else "D"
    limit = int(savings * r["saccoTimes"] + sales6 * r["saccoSalesPct"] / 100)
    limit = max(0, min(r["saccoMax"], limit))
    limit = limit // 100 * 100
    why_not = []
    if m.status != "active":
        why_not.append("Your membership is not active yet." if m.status == "pending" else "Your membership is suspended.")
    if months < r["saccoMinMonths"]:
        why_not.append(f"Loans open after {r['saccoMinMonths']} months as a member.")
    if savings < r["saccoMinSave"]:
        why_not.append(f"Save at least KES {r['saccoMinSave']:,} first.")
    if overdue:
        why_not.append("Clear your overdue loan first.")
    elif running:
        why_not.append("Finish your current loan or application first.")
    if limit <= 0 and not why_not:
        why_not.append("Save or sell more to get a loan limit.")
    return {"savings": savings, "sales6": sales6, "sales_all": sales_all, "months": months, "parts": parts,
            "score": score, "grade": grade, "limit": limit, "owed": owed, "overdue": overdue,
            "can_borrow": not why_not, "why_not": why_not,
            "can_withdraw": max(0, savings - owed) if m.status == "active" else 0, "rules": r}
