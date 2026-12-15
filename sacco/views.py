"""The Sacco for sellers, farmers, suppliers and buyers (/sacco/).

Members save through M-Pesa, the site records what they sell, and the loan limit grows with both.
The team reviews every loan and withdrawal in the control panel (/control/sacco/).
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import services
from .models import Entry, Loan, Member

member_only = login_required(login_url="/account/login/")


def _pay(amount, ref):
    return "/pay/?" + urlencode({"amount": amount, "ref": ref})


def _amount(request, name="amount"):
    try:
        return int(float(request.POST.get(name, "") or 0))
    except ValueError:
        return 0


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
        "r": r, "m": m, "st": st, "entries": m.entries.all()[:30], "sales": m.sales.all()[:30], "loans": loans,
        "join_link": _pay(r["saccoFee"], services.ref_join(m)) if m.status == "pending" and r["saccoFee"] > 0 else "",
        "months": list(range(1, r["saccoMaxMonths"] + 1))})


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
        fee = services.join_fee()
        if m.status == "pending" and fee > 0:
            messages.success(request, f"Your member number is {m.number}. Pay the joining fee to start saving.")
            return redirect(_pay(fee, services.ref_join(m)))
        messages.success(request, f"Welcome to the Sacco. Your member number is {m.number}.")
        return redirect("/sacco/")
    if m:
        return redirect("/sacco/")
    return render(request, "sacco/join.html", {"r": services.rules()})


def _me(request):
    m = Member.objects.filter(user=request.user).first()
    if not m:
        raise Http404
    return m


@member_only
@require_POST
def save(request):
    m = _me(request)
    if m.status != "active":
        messages.error(request, "Your membership is not active yet.")
        return redirect("/sacco/")
    amount = _amount(request)
    if not 10 <= amount <= services.MAX_PAY:
        messages.error(request, f"Save between KES 10 and KES {services.MAX_PAY:,} at a time.")
        return redirect("/sacco/")
    return redirect(_pay(amount, services.ref_save(m)))


@member_only
@require_POST
def withdraw(request):
    m = _me(request)
    st = services.standing(m)
    amount = _amount(request)
    if amount <= 0 or amount > st["can_withdraw"]:
        messages.error(request, f"You can ask for up to KES {st['can_withdraw']:,}"
                       + (" (savings held against your loan stay in)." if st["owed"] else "."))
        return redirect("/sacco/")
    Entry.objects.create(member=m, kind="withdrawal", amount=amount, status="pending", via="team",
                         note=request.POST.get("note", "").strip()[:200])
    messages.success(request, "Withdrawal request sent. The team sends it to your M-Pesa and records the code.")
    return redirect("/sacco/")


@member_only
@require_POST
def apply(request):
    m = _me(request)
    services.sync_sales([m])
    st = services.standing(m)
    r = st["rules"]
    amount, months = _amount(request), _amount(request, "months")
    purpose = request.POST.get("purpose", "").strip()[:200]
    errors = list(st["why_not"])
    if not errors:
        if not 500 <= amount <= st["limit"]:
            errors.append(f"Ask for between KES 500 and your limit of KES {st['limit']:,}.")
        if not 1 <= months <= r["saccoMaxMonths"]:
            errors.append(f"Choose 1 to {r['saccoMaxMonths']} months.")
        if not purpose:
            errors.append("Say what the loan is for.")
    if errors:
        for e in errors:
            messages.error(request, e)
        return redirect("/sacco/#loan")
    Loan.objects.create(member=m, amount=amount, months=months, rate=r["saccoRate"], purpose=purpose,
                        score=st["score"], limit=st["limit"])
    messages.success(request, "Loan application sent. The team reviews it and calls you.")
    return redirect("/sacco/")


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
        messages.success(request, "Application cancelled.")
    w = None if loan else m.entries.filter(pk=request.POST.get("entry"), kind="withdrawal", status="pending").first()
    if w:
        w.delete()
        messages.success(request, "Withdrawal request cancelled.")
    return redirect("/sacco/")
