"""One-off M-Pesa payments for the Shamba Yetu Lands site (site viewings, posting plans).

The land site cannot call M-Pesa itself, so it links here:
    /pay/?amount=1000&ref=VISIT-S034-AB12C
The customer enters their phone, approves the STK prompt, and sees the M-Pesa code to copy back.
"""
import logging
import re
from datetime import timedelta

from django.conf import settings
import json

from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import mpesa

from .models import Payment

logger = logging.getLogger("pay")

PHONE_LIMIT = (5, timedelta(minutes=10))   # prompts actually sent to one phone
IP_LIMIT = (15, timedelta(hours=1))        # prompts actually sent from one visitor
REUSE = timedelta(minutes=2)               # a prompt still waiting for the same payment is reused


def _names():
    """(payee, label): the "Pay to" name and business name from the site's Business details."""
    from store.models import Doc
    d = Doc.objects.filter(coll="site", key="info").first()
    info = (d.data if d else None) or {}
    label = (info.get("name") or "").strip() or settings.PAY_LABEL
    payee = (info.get("tillName") or "").strip() or settings.PAY_PAYEE or label
    return payee, label


def _allowed_amounts():
    """PAY_AMOUNTS plus the fees and plan prices set in Business details."""
    from store.models import Doc
    d = Doc.objects.filter(coll="site", key="info").first()
    info = (d.data if d else None) or {}
    extra = set()
    for k in ("vfee", "kfee", "p1", "p2", "p3"):
        try:
            v = int(float(info.get(k) or 0))
        except (TypeError, ValueError):
            v = 0
        if 0 < v <= 150000:
            extra.add(v)
    return set(settings.PAY_AMOUNTS) | extra


def _return_url(request):
    return "/account/" if request.user.is_authenticated and not request.user.is_staff else settings.PAY_RETURN_URL


def _key(pk):
    return salted_hmac("pay.wait", str(pk)).hexdigest()[:16]


def _purpose(ref):
    if ref.startswith("VISIT-"):
        return "Site viewing fee"
    if ref.startswith("SUB-"):
        return "Posting plan"
    if ref.startswith("ORD-"):
        return f"Order {ref[4:10]}"
    from sacco.services import purpose
    return purpose(ref) or "Payment"


def _order_amount(ref):
    """The amount still owed on a confirmed produce or lorry order, or None."""
    from store.models import Doc
    o = Doc.objects.filter(coll="orders", key=ref[4:].lower()).first()
    x = (o.data or {}) if o else {}
    if not o or x.get("payRef") != ref or x.get("paid") or x.get("status") != "confirmed":
        return None
    try:
        return int(float(x.get("total") or 0))
    except (TypeError, ValueError):
        return None


def _clean(request):
    """Validate amount and reference from the query string or form. Returns (amount, ref, error)."""
    src = request.POST if request.method == "POST" else request.GET
    ref = re.sub(r"[^A-Z0-9-]", "", (src.get("ref") or "").upper())[:40]
    try:
        amount = int(str(src.get("amount", "")).strip())
    except ValueError:
        amount = 0
    from sacco import services as sacco
    if sacco.allows_any_amount(ref):
        ok = 10 <= amount <= sacco.MAX_PAY
    elif ref.startswith("ORD-"):
        ok = _order_amount(ref) == amount > 0
    elif ref.startswith("JOIN-"):
        ok = amount > 0 and amount == sacco.join_fee()
    else:
        ok = amount in _allowed_amounts()
    if not ok:
        return amount, ref, "This payment link is not valid. Go back and use the Pay now button again."
    if not ref:
        return amount, ref, "This payment link has no reference. Go back and use the Pay now button again."
    return amount, ref, ""


def _ip(request):
    return (request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
            or request.META.get("REMOTE_ADDR") or None)


def start(request):
    amount, ref, error = _clean(request)
    payee, label = _names()
    ctx = {"amount": amount, "ref": ref, "purpose": _purpose(ref), "error": error,
           "label": label, "payee": payee, "return_url": _return_url(request),
           "phone": request.POST.get("phone", "")}
    if error or request.method != "POST":
        return render(request, "pay/start.html", ctx, status=400 if error else 200)

    phone = mpesa.format_phone(request.POST.get("phone", ""))
    if not phone:
        ctx["error"] = "Enter a valid Safaricom number, e.g. 0712 345 678."
        return render(request, "pay/start.html", ctx, status=400)

    now = timezone.now()
    ip = _ip(request)
    waiting = Payment.objects.filter(phone=phone, reference=ref, status="PENDING", created__gte=now - REUSE) \
        .exclude(checkout_request_id="").order_by("-created").first()
    if waiting:                                  # don't send a second prompt for the same payment
        return redirect("pay:wait", pk=waiting.pk, key=_key(waiting.pk))
    sent = Payment.objects.filter(phone=phone, created__gte=now - PHONE_LIMIT[1]).exclude(checkout_request_id="")
    if sent.count() >= PHONE_LIMIT[0]:
        oldest = sent.order_by("created")[sent.count() - PHONE_LIMIT[0]].created
        mins = max(1, -(-int((oldest + PHONE_LIMIT[1] - now).total_seconds()) // 60))
        last = Payment.objects.filter(phone=phone).exclude(result_desc="").order_by("-created").first()
        ctx["error"] = (f"{PHONE_LIMIT[0]} M-Pesa prompts were sent to this number in the last 10 minutes. "
                        f"To protect you, wait {mins} minute{'s' if mins > 1 else ''} and try again."
                        + (f" Last time M-Pesa said: {last.result_desc}" if last else ""))
        return render(request, "pay/start.html", ctx, status=429)
    if ip and Payment.objects.filter(ip=ip, created__gte=now - IP_LIMIT[1]).exclude(checkout_request_id="") \
            .count() >= IP_LIMIT[0]:
        ctx["error"] = "Too many payment attempts from this device. Try again in an hour, or call us."
        return render(request, "pay/start.html", ctx, status=429)

    qp = Payment.objects.create(reference=ref, purpose=ctx["purpose"], amount=amount, phone=phone, ip=ip)
    res = mpesa.stk_push(phone, amount, qp.account_ref, "Land site fee")
    if not res["ok"]:
        qp.status = "FAILED"
        qp.result_desc = res["error"][:255]
        qp.save(update_fields=["status", "result_desc"])
        ctx["error"] = res["error"]
        return render(request, "pay/start.html", ctx, status=502)
    qp.checkout_request_id = res["checkout_request_id"]
    qp.save(update_fields=["checkout_request_id"])
    return redirect("pay:wait", pk=qp.pk, key=_key(qp.pk))


def _get(pk, key):
    if not constant_time_compare(key, _key(pk)):
        raise Http404
    try:
        return Payment.objects.get(pk=pk)
    except Payment.DoesNotExist:
        raise Http404


@require_GET
def wait(request, pk, key):
    qp = _get(pk, key)
    payee, label = _names()
    return render(request, "pay/wait.html", {
        "qp": qp, "label": label, "payee": payee, "return_url": _return_url(request),
        "status_url": request.path + "status/",
    })


@require_GET
def status(request, pk, key):
    qp = _get(pk, key)
    if qp.status == "PENDING" and qp.checkout_request_id and request.GET.get("query") == "1":
        res = mpesa.stk_query(qp.checkout_request_id)
        if res["status"] == "paid":
            qp.status = "PAID"           # the receipt arrives with Safaricom's callback
            qp.save(update_fields=["status"])
            after_paid(qp)
        elif res["status"] == "failed":
            qp.status = "FAILED"
            qp.result_desc = res["desc"][:255]
            qp.save(update_fields=["status", "result_desc"])
    return JsonResponse({"status": qp.status.lower(), "receipt": qp.receipt,
                         "message": qp.result_desc or ""})


@csrf_exempt
@require_POST
def callback(request):
    """Safaricom posts the result here: MPESA_CALLBACK_URL?t=MPESA_CALLBACK_TOKEN."""
    token = settings.MPESA_CALLBACK_TOKEN
    if token and not constant_time_compare(request.GET.get("t", ""), token):
        logger.warning("M-Pesa callback with a wrong token from %s", _ip(request))
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Rejected"}, status=403)
    try:
        cb = json.loads(request.body).get("Body", {}).get("stkCallback", {})
    except (ValueError, AttributeError):
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Bad payload"})
    if not handle_callback(cb):
        logger.warning("M-Pesa callback for unknown request %s", cb.get("CheckoutRequestID"))
    return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})


def handle_callback(cb):
    """Record Safaricom's result. Returns True if it matched a payment."""
    qp = Payment.objects.filter(checkout_request_id=cb.get("CheckoutRequestID") or "-").first()
    if not qp:
        return False
    if qp.receipt:
        return True
    if str(cb.get("ResultCode")) == "0":
        meta = {i.get("Name"): i.get("Value") for i in cb.get("CallbackMetadata", {}).get("Item", [])}
        paid = int(float(meta.get("Amount", 0) or 0))
        qp.receipt = str(meta.get("MpesaReceiptNumber", ""))[:20]
        qp.paid_amount = paid
        if paid < qp.amount:
            qp.status = "FAILED"
            qp.result_desc = f"Underpaid: received KES {paid} of {qp.amount}"
        else:
            qp.status = "PAID"
    else:
        qp.status = "FAILED"
        qp.result_desc = str(cb.get("ResultDesc", "Payment failed"))[:255]
    qp.save()
    if qp.status == "PAID":
        after_paid(qp)
    logger.info("Payment %s → %s %s", qp.pk, qp.status, qp.receipt)
    return True


def after_paid(qp):
    """Things a paid payment unlocks: a booked site visit, Sacco savings, a loan repayment."""
    _mark_booking_paid(qp)
    try:
        from sacco.services import on_payment
        on_payment(qp)
    except Exception:  # never fail Safaricom's callback; the team can record it by hand
        logger.exception("Could not record payment %s in the Sacco", qp.pk)


def _mark_booking_paid(qp):
    """A site visit booked from an account is confirmed as soon as its fee is paid."""
    from store.models import Doc
    for d in Doc.objects.filter(coll="orders"):
        x = d.data or {}
        if x.get("payRef") == qp.reference and not x.get("paid"):
            status = x.get("status")
            if status == "pending":
                status = "confirmed"
            if x.get("poolId") and status == "confirmed":
                status = "paid"
            d.data = {**x, "paid": True, "code": qp.receipt, "status": status}
            d.save(update_fields=["data", "updated"])
            if x.get("poolId"):
                from control.views import recount_pool
                recount_pool(x["poolId"])
