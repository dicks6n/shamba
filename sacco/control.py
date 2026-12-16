"""Sacco pages in the control panel (/control/sacco/)."""
from django.contrib import messages
from django.db.models import Q, Sum
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from control.views import _ctx, team_only

from . import services
from .models import Card, Entry, Loan, Member, Repayment, Sale


def _who(request):
    return request.user.get_full_name() or request.user.get_username()


def _amount(request, name="amount"):
    try:
        return int(float(request.POST.get(name, "") or 0))
    except ValueError:
        return 0


def waiting():
    return (Loan.objects.filter(status__in=("applied", "approved")).count()
            + Entry.objects.filter(kind="withdrawal", status="pending").count())


@team_only
def overview(request):
    r = services.rules()
    services.sync_sales()
    q = request.GET.get("q", "").strip()
    qs = Member.objects.select_related("user")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(user__username__icontains=q) | Q(user__first_name__icontains=q))
    rows = [{"m": m, "st": services.standing(m, r)} for m in qs]
    rows.sort(key=lambda x: -x["st"]["score"])
    deposits = Entry.objects.filter(kind__in=Entry.PLUS, status="done").aggregate(s=Sum("amount"))["s"] or 0
    out = Entry.objects.exclude(kind__in=Entry.PLUS).filter(status="done").aggregate(s=Sum("amount"))["s"] or 0
    running = list(Loan.objects.filter(status="disbursed"))
    stats = [("Members", Member.objects.count()), ("Savings held", f"KES {deposits - out:,}"),
             ("Loans running", len(running)), ("Owed to the Sacco", f"KES {sum(ln.balance() for ln in running):,}"),
             ("Overdue loans", sum(1 for ln in running if ln.overdue())),
             ("Cards active", Card.objects.filter(status="active").count()),
             ("Sales recorded", f"KES {Sale.objects.aggregate(s=Sum('amount'))['s'] or 0:,}")]
    return render(request, "sacco/control.html", _ctx(
        request, "sacco", r=r, rows=rows, q=q, stats=stats,
        loans=Loan.objects.filter(status__in=("applied", "approved")).select_related("member__user"),
        withdrawals=Entry.objects.filter(kind="withdrawal", status="pending").select_related("member__user"),
        running=sorted(running, key=lambda ln: (not ln.overdue(), ln.due or timezone.localdate()))))


@team_only
def member(request, pk):
    m = Member.objects.select_related("user").filter(pk=pk).first()
    if not m:
        raise Http404
    if request.method == "POST":
        what = request.POST.get("do")
        amount = _amount(request)
        note = request.POST.get("note", "").strip()[:200]
        if what == "deposit" and amount > 0:
            Entry.objects.create(member=m, kind="deposit", amount=amount, via="team", by=_who(request),
                                 receipt=request.POST.get("receipt", "").strip()[:30], note=note)
            messages.success(request, f"Deposit of KES {amount:,} recorded.")
        elif what == "sale" and amount > 0:
            Sale.objects.create(member=m, source="team", key=f"team:{m.pk}:{services._code(10)}",
                                title=note or "Sale recorded by the team", amount=amount,
                                date=request.POST.get("date") or timezone.localdate())
            messages.success(request, f"Sale of KES {amount:,} recorded.")
        elif what == "delsale":
            Sale.objects.filter(member=m, pk=request.POST.get("id"), source="team").delete()
            messages.success(request, "Sale removed.")
        elif what in ("freeze", "unfreeze", "cancelcard"):
            c = m.cards.filter(pk=request.POST.get("id")).first()
            if c:
                c.status = {"freeze": "frozen", "unfreeze": "active", "cancelcard": "cancelled"}[what]
                c.save(update_fields=["status"])
                messages.success(request, f"Card ending {c.last4}: {c.get_status_display().lower()}.")
        elif what == "resetpin":
            m.pin = ""
            m.save(update_fields=["pin"])
            messages.success(request, "PIN cleared. The member sets a new one from their account.")
        elif what in ("active", "suspended"):
            m.status = what
            m.save(update_fields=["status"])
            messages.success(request, "Membership " + ("activated." if what == "active" else "suspended."))
        else:
            messages.error(request, "Enter an amount.")
        return redirect(f"/control/sacco/m/{m.pk}/")
    services.sync_sales([m])
    loans = list(m.loans.all())
    return render(request, "sacco/control_member.html", _ctx(
        request, "sacco", m=m, st=services.standing(m), entries=m.entries.select_related("card"),
        cards=m.cards.all(), sales=m.sales.all(), loans=loans,
        today=timezone.localdate().isoformat()))


@team_only
@require_POST
def loan_do(request, pk):
    loan = Loan.objects.filter(pk=pk).first()
    if not loan:
        raise Http404
    what = request.POST.get("do")
    back = request.POST.get("next", "")
    back = back if back.startswith("/control/") else "/control/sacco/"
    now = timezone.now()
    if what == "approve" and loan.status == "applied":
        amount = _amount(request) or loan.amount
        loan.amount, loan.status, loan.decided, loan.decided_by = amount, "approved", now, _who(request)
        msg = f"Approved KES {amount:,}. Send it by M-Pesa, then record the code."
    elif what == "reject" and loan.status in ("applied", "approved"):
        loan.status, loan.decided, loan.decided_by = "rejected", now, _who(request)
        loan.note = request.POST.get("note", "").strip()[:300]
        msg = "Loan not approved."
    elif what == "disburse" and loan.status == "approved":
        code = request.POST.get("receipt", "").strip()[:30]
        if not code:
            messages.error(request, "Enter the M-Pesa code of the money you sent.")
            return redirect(back)
        loan.status, loan.disbursed, loan.disbursed_ref = "disbursed", timezone.localdate(), code
        msg = "Loan sent. Repayments are now tracked."
    elif what == "repay" and loan.status == "disbursed":
        amount = _amount(request)
        if amount <= 0:
            messages.error(request, "Enter the amount repaid.")
            return redirect(back)
        Repayment.objects.create(loan=loan, amount=amount, receipt=request.POST.get("receipt", "").strip()[:30],
                                 by=_who(request))
        services.settle(loan)
        loan.refresh_from_db()
        msg = f"Repayment of KES {amount:,} recorded." + (" The loan is fully repaid." if loan.status == "repaid" else "")
    else:
        raise Http404
    loan.save()
    messages.success(request, msg)
    return redirect(back)


@team_only
@require_POST
def entry_do(request, pk):
    e = Entry.objects.filter(pk=pk, kind="withdrawal", status="pending").first()
    if not e:
        raise Http404
    back = request.POST.get("next", "")
    back = back if back.startswith("/control/") else "/control/sacco/"
    if request.POST.get("do") == "paid":
        code = request.POST.get("receipt", "").strip()[:30]
        if not code:
            messages.error(request, "Enter the M-Pesa code of the money you sent.")
            return redirect(back)
        e.status, e.receipt, e.by = "done", code, _who(request)
        messages.success(request, f"Withdrawal of KES {e.amount:,} recorded as sent.")
    else:
        e.status, e.by = "rejected", _who(request)
        messages.success(request, "Withdrawal request turned down. The money stays in savings.")
    e.save()
    return redirect(back)
