"""Accounts for sellers, farmers and buyers (/account/).

Members sign up with their phone number. Sellers and farmers post land and produce, which waits
for the team's approval. Buyers book and pay for site visits. Everyone sees their own bookings,
orders and M-Pesa payments.
"""
import json
import re
import secrets
import string
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from pay.models import Payment
from pay.mpesa import format_phone
from store.models import Asset, Doc
from store.views import IMAGE_TYPES, MAX_UPLOAD

from .models import Profile

member_only = login_required(login_url="/account/login/")

ROLES = [("buyer", "I want to buy or lease land, or buy produce"),
         ("seller", "I want to sell or lease out land"),
         ("farmer", "I want to sell farm produce")]
PLANS = [("STARTER", "Starter", "p1", 500, "n1", 5), ("BUSINESS", "Business", "p2", 1500, "n2", 20),
         ("UNLIMITED", "Unlimited", "p3", 3000, None, None)]
VISIT_STATUS = {"pending": "Waiting for payment check", "confirmed": "Paid and confirmed",
                "done": "Visit done", "cancelled": "Cancelled"}
ORDER_STATUS = {"pending": "New", "confirmed": "Confirmed", "road": "Out for delivery", "delivered": "Delivered",
                "cancelled": "Cancelled", "paid": "Paid", "collected": "Collected"}


# --- helpers ---------------------------------------------------------------------------------
def _site():
    d = Doc.objects.filter(coll="site", key="info").first()
    return (d.data if d else None) or {}


def _num(v, default):
    try:
        return int(float(v)) if str(v).strip() != "" else default
    except (TypeError, ValueError):
        return default


def _next(request, default="/account/"):
    n = request.POST.get("next") or request.GET.get("next") or default
    return n if url_has_allowed_host_and_scheme(n, {request.get_host()}, require_https=request.is_secure()) else default


def _local(phone254):
    return "0" + phone254[3:] if phone254.startswith("254") else phone254


def _counties():
    try:
        loc = json.loads((Path(settings.BASE_DIR) / "locations.json").read_text(encoding="utf-8"))
        return {c[0]: c[1] for c in loc["c"]}
    except (OSError, ValueError, KeyError, IndexError):
        return {}


def _ref(prefix, county):
    code = str(_counties().get(county, "000")).zfill(3)[-3:]
    return f"{prefix}{code}-" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(5))


def _new_id():
    return "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(20))


def _mine(user, coll):
    return [d for d in Doc.objects.filter(coll=coll) if (d.data or {}).get("owner") == user.pk]


def _plan_tag(user):
    return f"U{user.pk}"


def posting_status(user):
    """How many posts this member may still make, and why."""
    site = _site()
    free = _num(site.get("free"), 3)
    posts = _mine(user, "listings") + _mine(user, "produce") + _mine(user, "materials")
    month_ago = timezone.now() - timedelta(days=30)
    recent = [d for d in posts if d.created >= month_ago]
    paid = (Payment.objects.filter(status="PAID", created__gte=month_ago, reference__startswith="SUB-",
                                   reference__endswith="-" + _plan_tag(user)).order_by("-created"))
    plan = None
    for p in paid:
        for code, name, pk, pdef, nk, ndef in PLANS:
            if p.reference.startswith(f"SUB-{code}-"):
                limit = None if nk is None else _num(site.get(nk), ndef)
                if plan is None or (limit is None) or (plan["limit"] is not None and limit > plan["limit"]):
                    plan = {"name": name, "limit": limit, "until": p.created + timedelta(days=30), "receipt": p.receipt}
    if len(posts) < free:
        return {"can": True, "why": f"Free post {len(posts) + 1} of {free}.", "plan": plan, "free": free,
                "used": len(posts)}
    if plan and (plan["limit"] is None or len(recent) < plan["limit"]):
        left = "unlimited posts" if plan["limit"] is None else f"{plan['limit'] - len(recent)} posts left"
        return {"can": True, "why": f"{plan['name']} plan: {left} until {plan['until']:%d %b}.", "plan": plan,
                "free": free, "used": len(posts)}
    return {"can": False, "why": (f"You have used your {free} free posts." if not plan
                                  else f"You have used all the posts on your {plan['name']} plan this month."),
            "plan": plan, "free": free, "used": len(posts)}


def _plans(user):
    site = _site()
    out = []
    for code, name, pk, pdef, nk, ndef in PLANS:
        price = _num(site.get(pk), pdef)
        posts = "Unlimited posts" if nk is None else f"{_num(site.get(nk), ndef)} posts"
        ref = f"SUB-{code}-{_plan_tag(user)}"
        out.append({"name": name, "price": price, "posts": posts,
                    "link": "/pay/?" + urlencode({"amount": price, "ref": ref})})
    return out


def _save_photos(request, limit=12):
    keys = []
    for f in request.FILES.getlist("photos")[:limit]:
        ctype = (f.content_type or "").split(";")[0].lower()
        if ctype not in IMAGE_TYPES or f.size > MAX_UPLOAD:
            messages.warning(request, f"{f.name} was skipped: photos must be JPEG, PNG, WebP or GIF, under 10 MB.")
            continue
        key = secrets.token_hex(16)
        f.name = key + IMAGE_TYPES[ctype]
        Asset.objects.create(key=key, file=f, content_type=ctype)
        keys.append(key)
    return keys


# --- sign up, log in, log out -------------------------------------------------------------------
def signup(request):
    if request.user.is_authenticated:
        return redirect(_next(request))
    User = get_user_model()
    form = {"name": "", "phone": "", "role": request.GET.get("role", "buyer")}
    errors = []
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip() for k in ("name", "phone", "role")}
        pw, pw2 = request.POST.get("password", ""), request.POST.get("password2", "")
        phone = format_phone(form["phone"])
        if not form["name"]:
            errors.append("Enter your name.")
        if not phone:
            errors.append("Enter a valid Kenyan phone number, e.g. 0712 345 678.")
        elif User.objects.filter(username=phone).exists():
            errors.append("This phone number already has an account. Log in instead.")
        if form["role"] not in dict(ROLES):
            form["role"] = "buyer"
        if pw != pw2:
            errors.append("The two passwords don't match.")
        else:
            try:
                validate_password(pw)
            except ValidationError as e:
                errors.extend(e.messages)
        if not errors:
            user = User.objects.create_user(phone, password=pw, first_name=form["name"][:150])
            Profile.objects.create(user=user, phone=phone, role=form["role"])
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, f"Welcome, {form['name']}. Your account is ready.")
            return redirect(_next(request))
    return render(request, "members/signup.html", {"form": form, "errors": errors, "roles": ROLES,
                                                   "next": _next(request, "")})


def login_view(request):
    if request.user.is_authenticated:
        return redirect(_next(request))
    error, phone_in = "", ""
    if request.method == "POST":
        phone_in = request.POST.get("phone", "").strip()
        phone = format_phone(phone_in) or phone_in
        user = authenticate(request, username=phone, password=request.POST.get("password", ""))
        if user is None:
            error = "That phone number and password don't match. Try again."
        else:
            login(request, user)
            return redirect(_next(request, "/control/" if user.is_staff else "/account/"))
    return render(request, "members/login.html", {"error": error, "phone": phone_in, "next": _next(request, "")})


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "You have logged out.")
    return redirect("/")


# --- my account -----------------------------------------------------------------------------
@member_only
def home(request):
    user = request.user
    profile = Profile.objects.filter(user=user).first()
    phone = profile.phone if profile else user.username
    local = _local(phone)

    def phone_match(d):
        p = format_phone(str((d or {}).get("phone", "")))
        return p == phone

    posts = []
    for coll, kind in (("listings", "land"), ("produce", "produce"), ("materials", "materials")):
        for d in _mine(user, coll):
            x = d.data or {}
            live = x.get("review") not in ("pending",)
            posts.append({"id": d.key, "kind": kind, "title": x.get("title") or f"{x.get('crop', '')} {x.get('variety', '')}".strip(),
                          "live": live, "ref": x.get("ref", ""), "created": d.created,
                          "photo": f"/_blob/{x['photos'][0]}" if x.get("photos") and isinstance(x["photos"][0], str) else "",
                          "link": f"/land/{d.key}/" if kind == "land" else f"/materials/{d.key}/" if kind == "materials"
                          else f"/produce/{d.key}/"})
    posts.sort(key=lambda p: p["created"], reverse=True)
    from market.views import _describe, _my_trucks
    visits, orders = [], []
    for d in Doc.objects.filter(coll="orders"):
        x = d.data or {}
        if x.get("owner") != user.pk and not phone_match(x):
            continue
        item = {"id": d.key, "x": x, "created": d.created}
        if x.get("kind") == "visit":
            item["status"] = VISIT_STATUS.get(x.get("status"), "New")
            item["pay"] = ("/pay/?" + urlencode({"amount": x.get("fee"), "ref": x.get("payRef")})
                           if x.get("payRef") and not x.get("paid") and x.get("status") == "pending" and _num(x.get("fee"), 0) > 0
                           else "")
            visits.append(item)
        else:
            item["status"] = ORDER_STATUS.get(x.get("status"), "New")
            info = _describe(d) if x.get("kind") != "material" else None
            if info:
                item.update(track=f"/orders/{d.key}/", what=info["what"], step=info["step"], pay_url=info["pay_url"],
                            num=info["num"], total=info["total"], where=info["where"], waiting_owner=info["waiting_owner"],
                            cancelled=info["cancelled"])
            else:
                item.update(what=f"{x.get('qty', '')} {x.get('unit', '')} {x.get('title', '')}".strip(),
                            total=f"KES {int(_num(x.get('total'), 0)):,}" if x.get("total") else "",
                            step={"pending": 0, "confirmed": 1, "road": 3, "delivered": 4}.get(x.get("status"), 0),
                            cancelled=x.get("status") == "cancelled", num=d.key[:6].upper(), link=f"/materials/{x.get('materialId', '')}/"
                            if x.get("materialId") else "")
            item["pct"] = 100 if item.get("step", 0) >= 4 else 10 + item.get("step", 0) * 22
            item["done"] = item.get("step", 0) >= 4 or x.get("status") in ("delivered", "collected")
            orders.append(item)
    visits.sort(key=lambda v: v["created"], reverse=True)
    orders.sort(key=lambda v: v["created"], reverse=True)
    payments = Payment.objects.filter(phone=phone)[:20]
    sacco = None
    from sacco.models import Member as SaccoMember
    sm = SaccoMember.objects.filter(user=user).first()
    if sm:
        from sacco import services as sacco_services
        sacco_services.sync_sales([sm])
        st = sacco_services.standing(sm)
        sacco = {"name": sacco_services.rules()["name"], "savings": st["savings"], "limit": st["limit"],
                 "score": st["score"]}
    trucks = _my_trucks(request)
    lorry_jobs = sum(1 for d in Doc.objects.filter(coll="pools")
                     if (d.data or {}).get("truckId") in trucks and (d.data or {}).get("status") == "asked")
    attention = []
    for o in orders:
        if o.get("pay_url"):
            attention.append(("pay", f"Order {o['num']} is confirmed. Pay {o['total']} by M-Pesa.", o["pay_url"], "Pay now"))
    for v in visits:
        if v.get("pay"):
            attention.append(("pay", f"Pay the viewing fee for {v['x'].get('title') or 'your site visit'}.", v["pay"], "Pay now"))
    if lorry_jobs:
        attention.append(("truck", f"{lorry_jobs} new load{'s' if lorry_jobs > 1 else ''} waiting for your lorry.",
                          "/lorries/mine/", "Accept"))
    waiting_posts = [p for p in posts if not p["live"]]
    if waiting_posts:
        attention.append(("wait", f"{len(waiting_posts)} post{'s' if len(waiting_posts) > 1 else ''} waiting for our team to check.",
                          "#posts", "See"))
    posting = posting_status(user)
    if not posting["can"]:
        attention.append(("plan", "Your free posts are used up. Choose a plan to post more.", "#posts", "See plans"))
    name = user.get_full_name() or user.get_short_name() or ""
    initials = "".join(w[0] for w in name.split()[:2]).upper() or "Me"
    paid_total = sum(p.amount for p in payments if p.status == "PAID")
    stats = [("Live posts", sum(1 for p in posts if p["live"]), "#posts"),
             ("Waiting", len(waiting_posts), "#posts"),
             ("Open orders", sum(1 for o in orders if not o.get("done") and not o.get("cancelled")), "#orders"),
             ("Site visits", len(visits), "#visits")]
    return render(request, "members/home.html", {
        "initials": initials, "attention": attention, "stats": stats, "paid_total": paid_total,
        "trucks": bool(trucks), "lorry_jobs": lorry_jobs, "profile": profile, "phone": local, "posts": posts, "visits": visits, "orders": orders,
        "payments": payments, "sacco": sacco, "posting": posting, "plans": _plans(user),
        "seller": bool(posts) or (profile and profile.role in ("seller", "farmer"))})


def _map_ctx():
    from market.near import map_ctx
    return map_ctx()


@member_only
def password(request):
    error = ""
    if request.method == "POST":
        if not request.user.check_password(request.POST.get("old", "")):
            error = "Your current password is wrong."
        elif request.POST.get("new") != request.POST.get("new2"):
            error = "The two new passwords don't match."
        else:
            try:
                validate_password(request.POST.get("new", ""), request.user)
                request.user.set_password(request.POST["new"])
                request.user.save()
                update_session_auth_hash(request, request.user)
                messages.success(request, "Password changed.")
                return redirect("/account/")
            except ValidationError as e:
                error = " ".join(e.messages)
    return render(request, "members/password.html", {"error": error})


# --- posting ----------------------------------------------------------------------------------
LAND_FIELDS = ["title", "kind", "price", "basis", "size", "unit", "county", "constituency", "ward", "area",
               "landmark", "deed", "tenure", "use", "desc"]
PRODUCE_FIELDS = ["crop", "variety", "grade", "price", "unit", "qty", "min", "ready", "county", "constituency",
                  "ward", "area", "desc"]
MATERIAL_FIELDS = ["cat", "title", "grade", "price", "unit", "min", "stock", "delivery", "deliveryNote", "county",
                   "constituency", "ward", "area", "desc"]
NUMBERS = {"price", "size", "qty", "min", "dprice"}


@member_only
def sell(request, what="land"):
    from materials.views import CAT, CATEGORIES, DELIVERY
    if what not in ("land", "produce", "materials"):
        raise Http404
    status = posting_status(request.user)
    fields = {"land": LAND_FIELDS, "produce": PRODUCE_FIELDS, "materials": MATERIAL_FIELDS}[what]
    data, errors = {"kind": "sale", "basis": "total price",
                    "unit": {"land": "acres", "produce": "bag (90 kg)", "materials": ""}[what],
                    "cat": request.GET.get("cat", "ballast"), "delivery": "both"}, []
    if request.method == "POST":
        data = {k: request.POST.get(k, "").strip() for k in fields}
        for k in NUMBERS & set(fields):
            data[k] = _num(data[k], "")
        need = {"land": ["title", "price", "county"], "produce": ["crop", "price", "county", "unit"],
                "materials": ["title", "price", "county", "unit"]}[what]
        if what == "materials":
            if data.get("cat") not in CAT:
                data["cat"] = "other"
            if data.get("delivery") not in dict(DELIVERY):
                data["delivery"] = "both"
        missing = [k for k in need if data.get(k) in ("", None)]
        if missing:
            errors.append("Fill in " + ", ".join(m.replace("crop", "the crop") for m in missing) + ".")
        if data.get("county") and data["county"] not in _counties():
            errors.append("Choose the county from the list.")
        if not request.POST.get("agree"):
            errors.append("Confirm that the details are true and that you may sell or lease this.")
        if not status["can"]:
            errors.append(status["why"] + " Choose a plan below to keep posting.")
        if not errors:
            profile = Profile.objects.filter(user=request.user).first()
            phone = _local(profile.phone if profile else request.user.username)
            photos = _save_photos(request)
            from market.near import read_point
            data.update(read_point(request.POST, "at"))
            data.update({"owner": request.user.pk, "name": request.user.get_full_name() or phone, "phone": phone,
                         "photos": photos, "credits": [], "review": "pending",
                         "created": int(timezone.now().timestamp() * 1000), "source": "account"})
            if what == "land":
                data.update({"ref": _ref("S" if data.get("kind") != "lease" else "L", data["county"]),
                             "status": "available", "checks": {}, "feats": [ln.strip() for ln in
                             request.POST.get("feats", "").splitlines() if ln.strip()],
                             "role": request.POST.get("role", "owner")})
                coll = "listings"
            elif what == "materials":
                data.update({"ref": _ref("M", data["county"]), "status": "available"})
                coll = "materials"
            else:
                data.update({"ref": _ref("F", data["county"]), "status": "available"})
                coll = "produce"
            Doc.objects.create(coll=coll, key=_new_id(), data=data)
            messages.success(request, "Sent to our team. " + (
                "We will call you to arrange the four checks. Your plot goes live once they are done."
                if what == "land" else "It goes live as soon as the team approves it."))
            return redirect("/account/")
    return render(request, "members/sell.html", {
        "what": what, "data": data, "errors": errors, "status": status, "plans": _plans(request.user),
        "counties": sorted(_counties()), "cats": CATEGORIES, "deliveries": DELIVERY,
        "pin": {k: request.POST.get(f"at_{k}", "") for k in ("lat", "lng", "acc", "how", "place")}, **_map_ctx()})


@member_only
@require_POST
def withdraw(request, what, key):
    coll = {"land": "listings", "produce": "produce", "materials": "materials"}.get(what)
    d = Doc.objects.filter(coll=coll, key=key).first() if coll else None
    if not d or (d.data or {}).get("owner") != request.user.pk:
        raise Http404
    d.delete()
    messages.success(request, "Your post was removed.")
    return redirect("/account/")


# --- site visits ------------------------------------------------------------------------------
@member_only
def visit(request, key):
    site = _site()
    if key == "verify":
        listing, kind = None, "verify"
        fee = _num(site.get("kfee"), 0)
    else:
        d = Doc.objects.filter(coll="listings", key=key).first()
        if not d or (d.data or {}).get("review") == "pending":
            raise Http404
        listing, kind = d.data, "view"
        fee = _num(site.get("vfee"), 1000)
    profile = Profile.objects.filter(user=request.user).first()
    phone = _local(profile.phone if profile else request.user.username)
    form = {"date": "", "time": "10:00", "meet": "", "people": "1", "note": ""}
    errors = []
    today = timezone.localdate()
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip()[:300] for k in form}
        try:
            day = datetime.strptime(form["date"], "%Y-%m-%d").date()
            if day < today:
                errors.append("Choose a date from today on.")
        except ValueError:
            errors.append("Choose a date.")
        if kind == "verify" and not form["meet"]:
            errors.append("Tell us where the land is.")
        if not errors:
            okey = _new_id()
            ref = (listing or {}).get("ref") or ("CHECK" if kind == "verify" else "LAND")
            pay_ref = f"VISIT-{ref}-{okey[:5].upper()}"
            Doc.objects.create(coll="orders", key=okey, data={
                "kind": "visit", "vtype": kind, "listingId": key if listing else "", "ref": (listing or {}).get("ref", ""),
                "title": (listing or {}).get("title", "") or "Verification visit", "date": form["date"],
                "time": form["time"], "meet": form["meet"], "people": form["people"], "note": form["note"],
                "name": request.user.get_full_name() or phone, "phone": phone, "owner": request.user.pk,
                "fee": fee, "payRef": pay_ref, "code": "", "status": "pending",
                "created": int(timezone.now().timestamp() * 1000)})
            if fee > 0:
                return redirect("/pay/?" + urlencode({"amount": fee, "ref": pay_ref}))
            messages.success(request, "Booked. Our team will call you to confirm the time.")
            return redirect("/account/")
    return render(request, "members/visit.html", {"listing": listing, "kind": kind, "fee": fee, "form": form,
                                                  "errors": errors, "today": today.isoformat()})
