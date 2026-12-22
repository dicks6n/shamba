"""Sacco rules: settings, sales records, the loan score and limit, and M-Pesa payments."""
import secrets
import string
from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from store.models import Doc

from .models import Card, Entry, Loan, Member, Repayment, Sale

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
        done = Entry.objects.filter(payment=qp).first()
        if done:
            if qp.receipt and not done.receipt:          # the receipt came later with Safaricom's callback
                done.receipt = qp.receipt
                done.save(update_fields=["receipt"])
        else:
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


# --- banking: transfers, cards, card payments ------------------------------------------------
class BankError(Exception):
    """A payment or transfer that can't go through; the message is shown to the member."""


def find_member(who):
    """A member by account number (SY00001) or phone (0712…/2547…)."""
    from pay.mpesa import format_phone
    who = (who or "").strip().upper().replace(" ", "")
    if not who:
        return None
    m = Member.objects.filter(number=who).select_related("user").first()
    if not m:
        phone = format_phone(who)
        if phone:
            m = Member.objects.filter(user__username=phone).select_related("user").first()
    return m


def available(m):
    """Money the member may spend or send now: savings less what is held against a loan."""
    return standing(m)["can_withdraw"]


def _check_pin(m, pin):
    if not m.pin:
        raise BankError("Set your PIN first.")
    if not m.check_pin(pin):
        raise BankError("Wrong PIN.")


@transaction.atomic
def send(m, to, amount, pin, note=""):
    m = Member.objects.select_for_update().get(pk=m.pk)
    _check_pin(m, pin)
    other = find_member(to)
    if not other:
        raise BankError("No member with that account number or phone.")
    if other.pk == m.pk:
        raise BankError("You can't send money to yourself.")
    if other.status != "active" or m.status != "active":
        raise BankError("Both accounts must be active.")
    if amount < 10:
        raise BankError("Send at least KES 10.")
    if amount > available(m):
        raise BankError(f"You can send up to KES {available(m):,}.")
    note = note[:200]
    out = Entry.objects.create(member=m, kind="transfer_out", amount=amount, via="team",
                               other=f"{other.name} · {other.number}", note=note, by="Member")
    Entry.objects.create(member=other, kind="transfer_in", amount=amount, via="team",
                         other=f"{m.name} · {m.number}", note=note, by="Member")
    return out, other


def _card_number():
    while True:
        body = "9254" + "".join(secrets.choice(string.digits) for _ in range(11))
        digits = [int(c) for c in body]
        total = 0
        for i, d in enumerate(reversed(digits)):
            if i % 2 == 0:
                d *= 2
                d = d - 9 if d > 9 else d
            total += d
        num = body + str((10 - total % 10) % 10)
        if not Card.objects.filter(number=num).exists():
            return num


def new_card(m, label="My card", colour="black", limit=20000):
    if m.cards.exclude(status="cancelled").count() >= 3:
        raise BankError("You can have up to 3 cards. Cancel one first.")
    today = timezone.localdate()
    return Card.objects.create(member=m, number=_card_number(), cvv="".join(secrets.choice(string.digits) for _ in range(3)),
                               expiry=today.replace(year=today.year + 3, day=1), label=label[:40] or "My card",
                               colour=colour if colour in dict(Card.COLOURS) else "black",
                               daily_limit=max(100, min(int(limit or 20000), MAX_PAY)))


@transaction.atomic
def card_pay(card, amount, pin, what, order_key=""):
    """Spend from the member's balance with a card. Returns the Entry."""
    card = Card.objects.select_related("member__user").select_for_update().get(pk=card.pk)
    m = card.member
    _check_pin(m, pin)
    if card.status != "active":
        raise BankError("This card is frozen." if card.status == "frozen" else "This card is cancelled.")
    if card.expiry < timezone.localdate():
        raise BankError("This card has expired.")
    if m.status != "active":
        raise BankError("Your Sacco account is not active.")
    if amount <= 0:
        raise BankError("Nothing to pay.")
    if card.spent_today() + amount > card.daily_limit:
        raise BankError(f"Over this card's daily limit of KES {card.daily_limit:,}.")
    if amount > available(m):
        raise BankError(f"Not enough money. You have KES {available(m):,} free to spend.")
    return Entry.objects.create(member=m, kind="card", amount=amount, via="team", card=card,
                                other=what[:150], note=order_key[:200], by="Card")


@transaction.atomic
def settle_card_order(order_doc, status):
    """A card-paid order changed status: refund the buyer if cancelled; pay the supplier's
    Sacco account when delivered. Each happens once."""
    x = dict(order_doc.data or {})
    if x.get("paidBy") != "card":
        return None
    msg = None
    if status == "cancelled" and not x.get("refunded") and not x.get("credited"):
        buyer = Member.objects.filter(pk=x.get("cardMember")).first()
        if buyer:
            Entry.objects.create(member=buyer, kind="refund", amount=int(x.get("total") or 0), via="team",
                                 other=f"Cancelled order: {x.get('title', '')}"[:150], note=order_doc.key)
            x["refunded"] = True
            msg = f"KES {int(x.get('total') or 0):,} refunded to the buyer's Sacco account."
    elif status == "delivered" and not x.get("credited") and not x.get("refunded"):
        seller = Member.objects.filter(user_id=x.get("supplierOwner")).first()
        if seller and seller.status == "active":
            Entry.objects.create(member=seller, kind="sale_in", amount=int(x.get("total") or 0), via="team",
                                 other=f"Sold: {x.get('qty', '')} {x.get('unit', '')} {x.get('title', '')}"[:150],
                                 note=order_doc.key)
            x["credited"] = True
            msg = f"KES {int(x.get('total') or 0):,} paid into the supplier's Sacco account."
        else:
            x["credited"] = "team"
            msg = "Paid by card. The supplier has no Sacco account, so pay them from the business."
    if msg:
        order_doc.data = x
        order_doc.save(update_fields=["data", "updated"])
    return msg
