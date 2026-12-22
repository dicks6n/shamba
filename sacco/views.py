"""The Sacco for sellers, farmers, suppliers and buyers (/sacco/): a simple bank account.

Members save through M-Pesa, send money to other members, pay on the site with virtual
Shamba Pay cards, ask to withdraw to M-Pesa, and borrow. Sales on the site are recorded and
raise the loan limit. The team reviews loans and withdrawals at /control/sacco/.
"""
import csv
from datetime import datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services
from .models import Card, Entry, Loan, Member
from .services import BankError

member_only = login_required(login_url="/account/login/")

ACTIONS = {  # key -> (English, Swahili, one line)
    "save": ("Save", "Weka akiba", "Put money in your account with M-Pesa."),
    "send": ("Send", "Tuma pesa", "Send money to another member, free and instant."),
    "withdraw": ("Withdraw", "Toa pesa", "Take money out to your M-Pesa."),
    "loan": ("Loan", "Mkopo", "Borrow. Your limit grows as you save and sell."),
    "pin": ("PIN", "Namba ya siri", "Your 4-digit PIN protects sending and card payments."),
}


def _pay(amount, ref):
    return "/pay/?" + urlencode({"amount": amount, "ref": ref})


def _amount(request, name="amount"):
    try:
        return int(float(request.POST.get(name, "") or 0))
    except ValueError:
        return 0


def _me(request):
    m = Member.objects.filter(user=request.user).select_related("user").first()
    if not m:
        raise Http404
    return m


def home(request):
    r = services.rules()
    m = Member.objects.filter(user=request.user).first() if request.user.is_authenticated else None
    if not m:
        return render(request, "sacco/about.html", {"r": r})
    services.sync_sales([m])
    st = services.standing(m, r)
    loans = list(m.loans.all())
    for ln in loans:
        ln.pay_left = ln.balance()
    return render(request, "sacco/home.html", {
        "r": r, "m": m, "st": st, "entries": m.entries.select_related("card")[:8], "sales": m.sales.all()[:5],
        "loans": loans, "cards": m.cards.exclude(status="cancelled"), "actions": ACTIONS,
        "today": timezone.localdate().strftime("%Y%m%d"),
        "join_link": _pay(r["saccoFee"], services.ref_join(m)) if m.status == "pending" and r["saccoFee"] > 0 else ""})


@member_only
def join(request):
    if request.user.is_staff:
        messages.error(request, "Team accounts can't join. Log in with a member account.")
        return redirect("/sacco/")
    m = Member.objects.filter(user=request.user).first()
    if request.method == "POST" and not m:
        if not request.POST.get("agree"):
            messages.error(request, "Tick the box to agree to the Sacco rules.")
            return redirect("/sacco/join/")
        m = services.join(request.user, request.POST.get("id_number", "").strip(), request.POST.get("kin", "").strip(),
                          request.POST.get("kin_phone", "").strip())
        pin = request.POST.get("pin", "")
        if pin:
            if pin.isdigit() and len(pin) == 4 and pin == request.POST.get("pin2"):
                m.set_pin(pin)
            else:
                messages.warning(request, "Your PIN was not set: use 4 digits, the same twice. Set it under PIN.")
        fee = services.join_fee()
        if m.status == "pending" and fee > 0:
            messages.success(request, f"Your account number is {m.number}. Pay the joining fee to open it.")
            return redirect(_pay(fee, services.ref_join(m)))
        messages.success(request, f"Welcome. Your account number is {m.number}.")
        return redirect("/sacco/")
    if m:
        return redirect("/sacco/")
    return render(request, "sacco/join.html", {"r": services.rules()})


@member_only
def action(request, what):
    if what not in ACTIONS:
        raise Http404
    m = _me(request)
    services.sync_sales([m])
    st = services.standing(m)
    r = st["rules"]
    form = {k: request.POST.get(k, "").strip() for k in ("amount", "to", "note", "months", "purpose")} \
        if request.method == "POST" else {"to": request.GET.get("to", ""), "amount": request.GET.get("amount", ""),
                                          "months": "6"}
    error = ""
    if request.method == "POST":
        amount = _amount(request)
        try:
            if what != "pin" and m.status != "active":
                raise BankError("Your account is not active yet.")
            if what == "save":
                if not 10 <= amount <= services.MAX_PAY:
                    raise BankError(f"Save between KES 10 and KES {services.MAX_PAY:,} at a time.")
                return redirect(_pay(amount, services.ref_save(m)))
            if what == "send":
                out, other = services.send(m, form["to"], amount, request.POST.get("pin", ""), form["note"])
                messages.success(request, f"Sent KES {amount:,} to {other.name} ({other.number}).")
                return redirect("/sacco/")
            if what == "withdraw":
                if amount <= 0 or amount > st["can_withdraw"]:
                    raise BankError(f"You can take out up to KES {st['can_withdraw']:,}"
                                    + (" (money held against your loan stays in)." if st["owed"] else "."))
                if m.pin and not m.check_pin(request.POST.get("pin", "")):
                    raise BankError("Wrong PIN.")
                Entry.objects.create(member=m, kind="withdrawal", amount=amount, status="pending", via="team",
                                     note=form["note"][:200], other=m.phone)
                messages.success(request, f"Request sent. The team sends KES {amount:,} to {m.phone} on M-Pesa.")
                return redirect("/sacco/")
            if what == "loan":
                months = _amount(request, "months")
                if st["why_not"]:
                    raise BankError(" ".join(st["why_not"]))
                if not 500 <= amount <= st["limit"]:
                    raise BankError(f"Ask for between KES 500 and your limit of KES {st['limit']:,}.")
                if not 1 <= months <= r["saccoMaxMonths"]:
                    raise BankError(f"Choose 1 to {r['saccoMaxMonths']} months.")
                if not form["purpose"]:
                    raise BankError("Say what the loan is for.")
                Loan.objects.create(member=m, amount=amount, months=months, rate=r["saccoRate"],
                                    purpose=form["purpose"][:200], score=st["score"], limit=st["limit"])
                messages.success(request, "Loan request sent. The team checks it and calls you.")
                return redirect("/sacco/")
            if what == "pin":
                new, new2 = request.POST.get("new", ""), request.POST.get("new2", "")
                if m.pin and not request.user.check_password(request.POST.get("password", "")):
                    raise BankError("Your login password is wrong.")
                if not (new.isdigit() and len(new) == 4):
                    raise BankError("The PIN must be 4 numbers.")
                if new != new2:
                    raise BankError("The two PINs don't match.")
                if new in ("0000", "1234", "1111", "2580"):
                    raise BankError("Choose a PIN that is harder to guess.")
                m.set_pin(new)
                messages.success(request, "PIN saved.")
                return redirect(request.GET.get("next") if request.GET.get("next", "").startswith("/sacco/") else "/sacco/")
        except BankError as e:
            error = str(e)
    tries = []
    if what == "save":
        from pay.models import Payment
        from pay.views import _key
        for p in Payment.objects.filter(reference__startswith=f"SAVE-{m.number}-").order_by("-created")[:5]:
            tries.append({"p": p, "check": f"/pay/{p.pk}/{_key(p.pk)}/" if p.status == "PENDING" else ""})
    return render(request, "sacco/action.html", {
        "tries": tries, "what": what, "a": ACTIONS[what], "m": m, "st": st, "r": r, "form": form, "error": error,
        "months": list(range(1, r["saccoMaxMonths"] + 1))}, status=400 if error else 200)


# old form names still work
@member_only
@require_POST
def save(request):
    return action(request, "save")


@member_only
@require_POST
def repay(request, pk):
    m = _me(request)
    loan = m.loans.filter(pk=pk, status="disbursed").first()
    if not loan:
        raise Http404
    amount = min(_amount(request), loan.balance(), services.MAX_PAY)
    if amount < 10:
        messages.error(request, "Enter at least KES 10.")
        return redirect("/sacco/")
    return redirect(_pay(amount, services.ref_loan(loan)))


@member_only
@require_POST
def cancel(request, pk):
    m = _me(request)
    loan = m.loans.filter(pk=pk, status="applied").first()
    if loan:
        loan.status = "cancelled"
        loan.save(update_fields=["status"])
        messages.success(request, "Loan request cancelled.")
    w = None if loan else m.entries.filter(pk=request.POST.get("entry"), kind="withdrawal", status="pending").first()
    if w:
        w.delete()
        messages.success(request, "Withdrawal request cancelled.")
    return redirect("/sacco/")


# --- cards ------------------------------------------------------------------------------------
@member_only
def cards(request):
    m = _me(request)
    if request.method == "POST":
        if not m.pin:
            messages.error(request, "Set your PIN first. You need it to pay with a card.")
            return redirect("/sacco/pin/?next=/sacco/cards/")
        if m.status != "active":
            messages.error(request, "Your account is not active yet.")
            return redirect("/sacco/cards/")
        try:
            c = services.new_card(m, request.POST.get("label", "").strip(), request.POST.get("colour", "black"),
                                  _amount(request, "limit") or 20000)
            messages.success(request, f"Your new card ending {c.last4} is ready to use.")
        except BankError as e:
            messages.error(request, str(e))
        return redirect("/sacco/cards/")
    reveal = None
    return render(request, "sacco/cards.html", {"m": m, "cards": m.cards.exclude(status="cancelled"),
                                                "colours": Card.COLOURS, "reveal": reveal,
                                                "st": services.standing(m)})


@member_only
@require_POST
def card_do(request, pk):
    m = _me(request)
    c = m.cards.filter(pk=pk).exclude(status="cancelled").first()
    if not c:
        raise Http404
    what = request.POST.get("do")
    if what == "reveal":
        if not m.check_pin(request.POST.get("pin", "")):
            messages.error(request, "Wrong PIN.")
            return redirect("/sacco/cards/")
        return render(request, "sacco/cards.html", {"m": m, "cards": m.cards.exclude(status="cancelled"),
                                                    "colours": Card.COLOURS, "reveal": c.pk,
                                                    "st": services.standing(m)})
    if what == "freeze":
        c.status = "frozen"
        messages.success(request, f"Card ending {c.last4} is frozen. Nobody can pay with it until you unfreeze it.")
    elif what == "unfreeze":
        c.status = "active"
        messages.success(request, f"Card ending {c.last4} works again.")
    elif what == "cancel":
        c.status = "cancelled"
        messages.success(request, f"Card ending {c.last4} is cancelled for good.")
    elif what == "limit":
        c.daily_limit = max(100, min(_amount(request, "limit"), services.MAX_PAY))
        messages.success(request, f"Daily limit set to KES {c.daily_limit:,}.")
    else:
        raise Http404
    c.save()
    return redirect("/sacco/cards/")


# --- statement --------------------------------------------------------------------------------
def _date(v):
    try:
        return datetime.strptime(v, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


@member_only
def statement(request):
    m = _me(request)
    today = timezone.localdate()
    start = _date(request.GET.get("from")) or today.replace(day=1)
    end = _date(request.GET.get("to")) or today
    rows = list(m.entries.filter(created__date__gte=start, created__date__lte=end)
                .exclude(status="rejected").select_related("card").order_by("created", "pk"))
    before = m.entries.filter(created__date__lt=start).exclude(status="rejected")
    opening = sum(e.amount if e.plus and e.status == "done" else 0 for e in before) \
        - sum(0 if e.plus else e.amount for e in before)
    bal = opening
    for e in rows:
        if e.plus:
            bal += e.amount if e.status == "done" else 0
        else:
            bal -= e.amount
        e.balance = bal
    if request.GET.get("csv"):
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = f'attachment; filename="statement-{m.number}-{start}-{end}.csv"'
        w = csv.writer(resp)
        w.writerow(["Date", "Type", "Details", "Money in", "Money out", "Balance", "Code"])
        w.writerow([start, "Opening balance", "", "", "", opening, ""])
        for e in rows:
            w.writerow([timezone.localtime(e.created).strftime("%Y-%m-%d %H:%M"), e.get_kind_display(),
                        e.other or e.note, e.amount if e.plus else "", "" if e.plus else e.amount, e.balance, e.receipt])
        return resp
    return render(request, "sacco/statement.html", {
        "m": m, "rows": rows, "opening": opening, "closing": bal, "start": start, "end": end,
        "money_in": sum(e.amount for e in rows if e.plus), "money_out": sum(e.amount for e in rows if not e.plus),
        "r": services.rules(), "now": timezone.localtime()})
