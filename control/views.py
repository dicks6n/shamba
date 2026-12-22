"""The team control panel (/control/): manage the land site in pages that look like the site."""
import json
import re
import secrets
import string
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.views import LoginView
from django.db.models import Q, Sum
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from pay.models import Payment
from store.models import Asset, Doc
from store.views import IMAGE_TYPES, MAX_UPLOAD

team_only = user_passes_test(lambda u: u.is_active and u.is_staff, login_url="/control/login/")

# Same labels the land page uses.
LAND_STATUS = [("available", "Available"), ("reserved", "Reserved"), ("sold", "Sold"), ("leased", "Leased out")]
LORRY_STATUS = [("asked", "Waiting for lorry owner"), ("open", "Filling"), ("full", "Full"), ("loading", "Loading"),
                ("road", "On the road"), ("delivered", "Delivered"), ("declined", "Owner said no")]
BASKET_STATUS = [("pending", "New"), ("confirmed", "Confirmed"), ("road", "Out for delivery"),
                 ("delivered", "Delivered"), ("cancelled", "Cancelled")]
VISIT_STATUS = [("pending", "New, check payment"), ("confirmed", "Paid and confirmed"),
                ("done", "Visit done"), ("cancelled", "Cancelled")]
SHARE_STATUS = [("pending", "Pending"), ("confirmed", "Confirmed"), ("paid", "Paid"),
                ("collected", "Collected"), ("cancelled", "Cancelled")]
PRODUCE_STATUS = [("available", "Available"), ("soldout", "Sold out")]
TRUCK_STATUS = [("pending", "Waiting for checks"), ("approved", "Approved"), ("paused", "Paused")]
LAND_CHECKS = [("visit", "Site visit"), ("search", "Official search"), ("docs", "Documents checked"),
               ("kyc", "Seller identity (KYC)")]
TRUCK_CHECKS = [("logbook", "Logbook or lease"), ("dl", "Driving licence"), ("ins", "Insurance"),
                ("insp", "Inspection")]

# Edit forms: (key, label, type, options). Types: text, number, area, select, date, tel, bool, list.
FIELDS = {
    "land": [
        ("title", "Title", "text", None), ("kind", "For", "select", [("sale", "Sale"), ("lease", "Lease")]),
        ("price", "Price (KES)", "number", None), ("basis", "Price basis", "text", None),
        ("size", "Size", "number", None), ("unit", "Unit", "text", None),
        ("county", "County", "county", None), ("constituency", "Constituency", "text", None),
        ("ward", "Ward", "text", None), ("area", "Town or area", "text", None),
        ("landmark", "Landmark", "text", None), ("tarmac", "Km from tarmac", "number", None),
        ("deed", "Title deed", "text", None), ("tenure", "Tenure", "text", None), ("use", "Best use", "text", None),
        ("feats", "Features (one per line)", "list", None), ("desc", "Description", "area", None),
        ("status", "Status", "select", LAND_STATUS), ("featured", "Show in Featured land", "bool", None),
        ("name", "Seller or agent name", "text", None), ("phone", "Seller phone", "tel", None),
    ],
    "produce": [
        ("crop", "Crop", "text", None), ("variety", "Variety", "text", None), ("grade", "Grade", "text", None),
        ("price", "Price (KES per unit)", "number", None), ("dprice", "Price at drop-off (KES)", "number", None),
        ("unit", "Unit", "text", None), ("qty", "Quantity available", "number", None),
        ("min", "Smallest order", "number", None), ("ready", "Ready from", "date", None),
        ("county", "County", "county", None), ("constituency", "Constituency", "text", None),
        ("ward", "Ward", "text", None), ("area", "Town or area", "text", None),
        ("desc", "Description", "area", None), ("status", "Status", "select", PRODUCE_STATUS),
        ("review", "Approval", "select", [("approved", "Approved, live"), ("pending", "Waiting for approval")]),
        ("name", "Farmer name", "text", None), ("phone", "Farmer phone", "tel", None),
    ],
    "lorries": [
        ("crop", "Crop", "text", None), ("variety", "Variety", "text", None), ("unit", "Unit", "text", None),
        ("capacity", "Lorry holds (units)", "number", None), ("reserved", "Units taken", "number", None),
        ("price1", "Starter price (KES)", "number", None), ("price2", "Trader price (KES)", "number", None),
        ("price3", "Wholesale price (KES)", "number", None), ("t2", "Trader from (units)", "number", None),
        ("t3", "Wholesale from (units)", "number", None), ("leaves", "Leaves on", "date", None),
        ("fromCounty", "From county", "county", None), ("fromArea", "From town or area", "text", None),
        ("status", "Status", "select", LORRY_STATUS),
        ("coordName", "Coordinator name", "text", None), ("coordPhone", "Coordinator phone", "tel", None),
    ],
    "materials": [
        ("cat", "Category", "select", None), ("title", "Title", "text", None),
        ("grade", "Size or grade", "text", None), ("price", "Price (KES per unit)", "number", None),
        ("unit", "Unit", "text", None), ("min", "Smallest order", "number", None),
        ("stock", "Available", "text", None),
        ("delivery", "Delivery", "select", None), ("deliveryNote", "Transport details", "text", None),
        ("county", "County", "county", None), ("constituency", "Constituency", "text", None),
        ("ward", "Ward", "text", None), ("area", "Quarry, yard or town", "text", None),
        ("desc", "Description", "area", None),
        ("status", "Status", "select", [("available", "Available"), ("soldout", "Sold out"), ("hidden", "Hidden")]),
        ("review", "Approval", "select", [("approved", "Approved, live"), ("pending", "Waiting for approval")]),
        ("name", "Supplier name", "text", None), ("phone", "Supplier phone", "tel", None),
    ],
    "transporters": [
        ("name", "Owner or driver", "text", None), ("phone", "Phone", "tel", None), ("type", "Lorry type", "text", None),
        ("cap", "Carries (tonnes)", "number", None), ("plate", "Number plate", "text", None),
        ("county", "Based in county", "county", None), ("town", "Town", "text", None),
        ("days", "Days available", "text", None), ("routes", "Routes", "area", None),
        ("ins", "Goods in transit insurance", "bool", None),
    ],
}
SITE_FIELDS = [
    ("name", "Business name", "text"), ("tag", "One line about you", "text"), ("phone", "Phone / WhatsApp", "tel"),
    ("email", "Email", "text"), ("office", "Office location", "text"),
    ("tillName", "Pay to (name buyers see; empty = business name)", "text"), ("till", "M-Pesa Till or Paybill number", "text"),
    ("payLink", "Online payment link", "text"), ("vfee", "Site viewing fee (KES)", "number"),
    ("kfee", "Verification visit fee (KES, empty = free)", "number"),
    ("free", "Free posts per seller", "number"), ("p1", "Starter plan, KES a month", "number"),
    ("n1", "Starter plan, posts a month", "number"), ("p2", "Business plan, KES a month", "number"),
    ("n2", "Business plan, posts a month", "number"), ("p3", "Unlimited plan, KES a month", "number"),
]
from sacco.services import RULES as _SACCO_RULES  # noqa: E402
SITE_FIELDS += [(k, label, "text" if k == "saccoName" else "number") for k, label, _ in _SACCO_RULES]
def _material_opts():
    from materials.views import CATEGORIES, DELIVERY
    for i, f in enumerate(FIELDS["materials"]):
        if f[0] == "cat":
            FIELDS["materials"][i] = (f[0], f[1], f[2], [(c[0], c[1]) for c in CATEGORIES])
        elif f[0] == "delivery":
            FIELDS["materials"][i] = (f[0], f[1], f[2], DELIVERY)


SECTIONS = {  # url name -> (collection, singular, plural)
    "land": ("listings", "plot", "Land"),
    "produce": ("produce", "produce listing", "Farm produce"),
    "lorries": ("pools", "lorry", "Shared lorries"),
    "transporters": ("transporters", "transporter", "Transporters"),
    "materials": ("materials", "material listing", "Building materials"),
}


def _kes(v):
    try:
        return f"KES {int(float(v)):,}"
    except (TypeError, ValueError):
        return ""


def _photo(d):
    ph = (d or {}).get("photos") or []
    first = ph[0] if ph else None
    if isinstance(first, dict):
        first = first.get("id")
    return f"/_blob/{first}" if first else ""


def _new_id():
    return "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(20))


def _counties():
    try:
        loc = json.loads((Path(settings.BASE_DIR) / "locations.json").read_text(encoding="utf-8"))
        return sorted(c[0] for c in loc["c"])
    except (OSError, ValueError, KeyError):
        return []


def _today():
    return timezone.localdate().isoformat()


def _site():
    d = Doc.objects.filter(coll="site", key="info").first()
    return d.data if d else {}


def _ctx(request, section, **kw):
    s = _site()
    waiting = {
        "land": sum(1 for d in Doc.objects.filter(coll="listings") if (d.data or {}).get("review") == "pending"),
        "produce": sum(1 for d in Doc.objects.filter(coll="produce") if (d.data or {}).get("review") == "pending"),
        "materials": sum(1 for d in Doc.objects.filter(coll="materials") if (d.data or {}).get("review") == "pending"),
        "orders": sum(1 for d in Doc.objects.filter(coll="orders")
                      if (d.data or {}).get("kind") != "visit" and (d.data or {}).get("status") == "pending"),
        "visits": sum(1 for d in Doc.objects.filter(coll="orders")
                      if (d.data or {}).get("kind") == "visit" and (d.data or {}).get("status") == "pending"),
        "transporters": sum(1 for d in Doc.objects.filter(coll="transporters")
                            if (d.data or {}).get("status", "pending") == "pending"),
    }
    try:
        from sacco.control import waiting as sacco_waiting
        waiting["sacco"] = sacco_waiting()
    except Exception:
        waiting["sacco"] = 0
    return {"section": section, "site_name": s.get("name") or "Shamba Yetu Lands",
            "logo": f"/_blob/{s['logo']}" if s.get("logo") else "", "waiting": waiting, **kw}


class TeamLogin(LoginView):
    template_name = "control/login.html"
    redirect_authenticated_user = True

    def get_context_data(self, **kw):
        return {**super().get_context_data(**kw), **_ctx(self.request, "login")}


# --- Dashboard ---------------------------------------------------------------------------------
@team_only
def dashboard(request):
    docs = {c: [d.data or {} for d in Doc.objects.filter(coll=c)] for c in
            ("listings", "produce", "pools", "orders", "transporters", "materials")}
    since = timezone.now() - timedelta(days=30)
    paid = Payment.objects.filter(status="PAID", created__gte=since)
    stats = [
        ("Plots live", sum(1 for d in docs["listings"] if d.get("review") != "pending"), "/control/land/"),
        ("Plots waiting", sum(1 for d in docs["listings"] if d.get("review") == "pending"), "/control/land/?show=pending"),
        ("Produce listings", len(docs["produce"]), "/control/produce/"),
        ("Materials listed", sum(1 for d in docs["materials"] if d.get("review") != "pending"), "/control/materials/"),
        ("Lorries filling", sum(1 for d in docs["pools"] if d.get("status") == "open"), "/control/lorries/"),
        ("New orders", sum(1 for d in docs["orders"] if d.get("kind") != "visit" and d.get("status") == "pending"),
         "/control/orders/"),
        ("New site visits", sum(1 for d in docs["orders"] if d.get("kind") == "visit" and d.get("status") == "pending"),
         "/control/visits/"),
    ]
    money = {"count": paid.count(), "total": paid.aggregate(s=Sum("amount"))["s"] or 0}
    recent = Payment.objects.all()[:6]
    return render(request, "control/dashboard.html", _ctx(request, "dashboard", stats=stats, money=money,
                                                           recent=recent))


# --- Land, produce, lorries, transporters -----------------------------------------------------
def _rows(section, show, q):
    coll = SECTIONS[section][0]
    rows = []
    for d in Doc.objects.filter(coll=coll):
        x = d.data or {}
        if section in ("land", "produce", "materials"):
            pending = x.get("review") == "pending"
        elif section == "transporters":
            pending = x.get("status", "pending") == "pending"
        else:
            pending = False
        if show == "pending" and not pending:
            continue
        title = x.get("title") or " ".join(p for p in (x.get("crop"), x.get("variety") and f"· {x['variety']}") if p) \
            or x.get("name") or d.key
        where = ", ".join(p for p in (x.get("area") or x.get("fromArea") or x.get("town"),
                                      x.get("county") or x.get("fromCounty")) if p)
        if q and q.lower() not in json.dumps(x, ensure_ascii=False).lower():
            continue
        row = {"id": d.key, "title": title, "where": where, "photo": _photo(x), "pending": pending, "data": x,
               "updated": d.updated, "sample": x.get("sample")}
        if section == "land":
            row["price"] = _kes(x.get("price"))
            row["sub"] = " · ".join(p for p in (("For lease" if x.get("kind") == "lease" else "For sale"),
                                                 x.get("basis"), x.get("ref")) if p)
            row["status_opts"] = LAND_STATUS
            row["checks"] = [(k, lab, (x.get("checks") or {}).get(k, "")) for k, lab in LAND_CHECKS]
            row["view"] = f"/land/{d.key}/"
        elif section == "produce":
            row["price"] = _kes(x.get("price")) + (f" / {x['unit']}" if x.get("unit") else "")
            row["sub"] = " · ".join(p for p in (f"{x.get('qty')} available" if x.get("qty") else "", x.get("grade"),
                                                 x.get("ref")) if p)
            row["status_opts"] = PRODUCE_STATUS
        elif section == "materials":
            from materials.views import CAT
            row["price"] = _kes(x.get("price")) + (f" / {x['unit']}" if x.get("unit") else "")
            row["sub"] = " · ".join(p for p in (CAT.get(x.get("cat"), CAT["other"])[1], x.get("grade"),
                                                 x.get("ref")) if p)
            row["status_opts"] = [("available", "Available"), ("soldout", "Sold out"), ("hidden", "Hidden")]
            row["view"] = f"/materials/{d.key}/"
        elif section == "lorries":
            row["price"] = _kes(x.get("price1")) + (f" / {x['unit']}" if x.get("unit") else "")
            cap, res = x.get("capacity") or 0, x.get("reserved") or 0
            row["fill"] = min(100, round(100 * float(res) / float(cap))) if cap else 0
            row["sub"] = f"{res} of {cap} taken · leaves {x.get('leaves') or 'date to be set'}"
            row["status_opts"] = LORRY_STATUS
            row["view"] = f"/lorries/{d.key}/owner/"
        else:
            row["price"] = x.get("plate", "")
            row["sub"] = " · ".join(p for p in (x.get("type"), f"{x.get('cap')} t" if x.get("cap") else "",
                                                 x.get("phone")) if p)
            row["status_opts"] = TRUCK_STATUS
            row["checks"] = [(k, lab, (x.get("checks") or {}).get(k, "")) for k, lab in TRUCK_CHECKS]
        row["status"] = x.get("status") or ("open" if section == "lorries" else row["status_opts"][0][0])
        rows.append(row)
    rows.sort(key=lambda r: (not r["pending"], -(r["data"].get("created") or 0)))
    return rows


@team_only
def section_list(request, section):
    if section not in SECTIONS:
        raise Http404
    show, q = request.GET.get("show", ""), request.GET.get("q", "").strip()
    return render(request, "control/list.html", _ctx(
        request, section, rows=_rows(section, show, q), show=show, q=q,
        singular=SECTIONS[section][1], plural=SECTIONS[section][2], has_checks=section in ("land", "transporters"),
        has_review=section in ("land", "produce", "materials")))


def _save_uploads(request, data):
    photos = list(data.get("photos") or [])
    for f in request.FILES.getlist("photos")[:12]:
        ctype = (f.content_type or "").split(";")[0].lower()
        if ctype not in IMAGE_TYPES or f.size > MAX_UPLOAD:
            messages.warning(request, f"{f.name} was skipped: photos must be JPEG, PNG, WebP or GIF, under 10 MB.")
            continue
        key = secrets.token_hex(16)
        f.name = key + IMAGE_TYPES[ctype]
        Asset.objects.create(key=key, file=f, content_type=ctype)
        photos.append(key)
    remove = set(request.POST.getlist("remove_photo"))
    photos = [p for p in photos if (p.get("id") if isinstance(p, dict) else p) not in remove]
    data["photos"] = photos
    if "credits" in data and isinstance(data["credits"], list):
        data["credits"] = [c for c in data["credits"] if not (isinstance(c, dict) and c.get("id") in remove)]


@team_only
def edit(request, section, key=None):
    if section not in SECTIONS:
        raise Http404
    coll, singular, plural = SECTIONS[section]
    _material_opts()
    doc = Doc.objects.filter(coll=coll, key=key).first() if key else None
    if key and not doc:
        raise Http404
    data = dict(doc.data) if doc else {}
    if request.method == "POST":
        for k, label, typ, opts in FIELDS[section]:
            raw = request.POST.get(k, "").strip()
            if typ == "bool":
                data[k] = k in request.POST
            elif typ == "number":
                try:
                    data[k] = float(raw) if "." in raw else int(raw) if raw else ""
                except ValueError:
                    data[k] = ""
            elif typ == "list":
                data[k] = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            else:
                data[k] = raw
        if section in ("land", "produce", "materials"):
            _save_uploads(request, data)
        if not doc:
            data["created"] = int(timezone.now().timestamp() * 1000)
            data.setdefault("photos", [])
            data.setdefault("credits", [])
            if section == "land":
                data["review"] = "pending"
                data["checks"] = {}
            if section == "materials":
                from members.views import _ref
                data["ref"] = _ref("M", data.get("county", ""))
            if section == "transporters":
                data["status"] = "pending"
                data["checks"] = {}
            doc = Doc(coll=coll, key=_new_id())
        data["updated"] = int(timezone.now().timestamp() * 1000)
        doc.data = data
        doc.save()
        messages.success(request, f"Saved {data.get('title') or data.get('crop') or data.get('name') or singular}.")
        if section == "land" and data.get("review") == "pending":
            messages.info(request, "This plot stays hidden from buyers until all four checks are ticked.")
        return redirect(f"/control/{section}/")
    fields = []
    for k, label, typ, opts in FIELDS[section]:
        v = data.get(k, "")
        if typ == "list":
            v = "\n".join(v) if isinstance(v, list) else v
        fields.append({"key": k, "label": label, "type": typ, "opts": opts, "value": v,
                       "wide": typ in ("area", "list") or k == "title"})
    photos = [p.get("id") if isinstance(p, dict) else p for p in (data.get("photos") or [])]
    return render(request, "control/edit.html", _ctx(
        request, section, doc=doc, fields=fields, photos=photos, counties=_counties(), singular=singular,
        plural=plural, can_photos=section in ("land", "produce", "materials")))


@team_only
@require_POST
def act(request, section, key):
    """Quick actions from the list: status, approve, checks, featured, delete."""
    coll = {**{s: v[0] for s, v in SECTIONS.items()}, "orders": "orders", "visits": "orders"}.get(section)
    doc = Doc.objects.filter(coll=coll, key=key).first() if coll else None
    if not doc:
        raise Http404
    data, what = dict(doc.data or {}), request.POST.get("do")
    back = request.POST.get("next") or f"/control/{section}/"
    if not back.startswith("/control/"):
        back = f"/control/{section}/"
    if what == "delete":
        doc.delete()
        messages.success(request, "Deleted.")
        return redirect(back)
    if what == "status":
        data["status"] = request.POST.get("value", "")[:20]
        msg = "Status updated."
        if coll == "orders" and data.get("paidBy") == "card":
            from sacco.services import settle_card_order
            note = settle_card_order(doc, data["status"])
            data = {**data, **{k: v for k, v in (doc.data or {}).items() if k in ("refunded", "credited")}}
            if note:
                msg += " " + note
    elif what == "approve":
        data["review"] = "approved"
        msg = "Approved. It is now live."
    elif what == "unapprove":
        data["review"] = "pending"
        msg = "Hidden until approved again."
    elif what == "feature":
        data["featured"] = not data.get("featured")
        msg = "Shown in Featured land." if data["featured"] else "Removed from Featured land."
    elif what == "checks":
        names = LAND_CHECKS if section == "land" else TRUCK_CHECKS
        old = data.get("checks") or {}
        checks = {k: (old.get(k) or _today()) for k, _ in names if request.POST.get("c_" + k)}
        data["checks"] = checks
        done = len(checks) == len(names)
        if section == "land":
            data["review"] = "verified" if done else "pending"
            data["verifiedBy"] = request.user.get_full_name() or request.user.get_username()
            msg = "Verified. The plot is now live." if done else "Checks saved. The plot stays hidden until all four are done."
        else:
            if not done and data.get("status") == "approved":
                data["status"] = "pending"
            msg = "Checks saved." + ("" if done else " Approve the transporter once all four are done.")
    elif what == "approve_truck":
        if len(data.get("checks") or {}) < len(TRUCK_CHECKS):
            messages.error(request, "Tick all four checks before approving.")
            return redirect(back)
        data["status"] = "approved"
        msg = "Transporter approved for loads."
    else:
        raise Http404
    data["updated"] = int(timezone.now().timestamp() * 1000)
    doc.data = data
    doc.save()
    if coll == "orders" and data.get("poolId"):
        recount_pool(data["poolId"])
    messages.success(request, msg)
    return redirect(back)


# --- Orders and site visits ------------------------------------------------------------------
@team_only
def orders(request, visits=False):
    tab = request.GET.get("tab", "")
    pools = {d.key: d.data or {} for d in Doc.objects.filter(coll="pools")}
    rows = []
    for d in Doc.objects.filter(coll="orders"):
        x = d.data or {}
        is_visit = x.get("kind") == "visit"
        if is_visit != visits:
            continue
        if x.get("kind") == "basket":
            kind, opts = "basket", BASKET_STATUS
            items = ", ".join(f"{i.get('qty')} × {i.get('crop')}" for i in x.get("items") or [])
            sub = " · ".join(p for p in (x.get("org"), items, _kes(x.get("total")),
                                          "Gate delivery" if x.get("kMode") == "gate" else "Stage pickup"
                                          if x.get("kMode") else "", x.get("date"), x.get("freq")) if p)
        elif x.get("kind") == "material":
            kind, opts = "material", BASKET_STATUS
            sub = " · ".join(p for p in (f"{x.get('qty')} {x.get('unit', '')} {x.get('title', '')}".strip(),
                                          _kes(x.get("total")),
                                          "Deliver to " + (x.get("addr") or "") + (f", {x['county']}" if x.get("county") else "")
                                          if x.get("mode") == "delivery" else "Buyer picks up",
                                          x.get("date") and f"needed {x['date']}",
                                          x.get("supplier") and f"supplier {x['supplier']} {x.get('supplierPhone', '')}".strip())
                             if p)
        elif is_visit:
            kind, opts = "visit", VISIT_STATUS
            sub = " · ".join(p for p in ("Verification visit" if x.get("vtype") == "verify" else "Site viewing",
                                          x.get("title"), f"{x.get('date', '')} {x.get('time', '')}".strip(),
                                          x.get("meet") and f"meet at {x['meet']}",
                                          x.get("people") and f"{x['people']} people") if p)
        else:
            kind, opts = "lorry", SHARE_STATUS
            p = pools.get(x.get("poolId"), {})
            sub = " · ".join(v for v in (f"{x.get('qty')} × {p.get('crop', 'lorry share')}", x.get("tier"),
                                          x.get("drop") and f"drop-off {x['drop']}") if v)
        if tab and tab != kind:
            continue
        digits = re.sub(r"\D", "", x.get("phone", ""))
        wa = "254" + digits[1:] if digits.startswith("0") else digits
        rows.append({"id": d.key, "kind": kind, "name": x.get("name", ""), "phone": x.get("phone", ""), "sub": sub,
                     "wa": wa if len(wa) == 12 and wa.startswith("254") else "",
                     "code": x.get("code", "") or (f"Paid by Shamba Pay card •{x.get('cardLast4', '')}"
                                                  if x.get("paidBy") == "card" else ""), "fee": _kes(x.get("fee")) if is_visit else "",
                     "status": x.get("status") or "pending", "opts": opts, "note": x.get("note", ""),
                     "created": datetime.fromtimestamp((x.get("created") or 0) / 1000,
                                                                tz=timezone.get_current_timezone())
                     if x.get("created") else None})
    rows.sort(key=lambda r: (r["status"] != "pending", -(r["created"].timestamp() if r["created"] else 0)))
    if visits:
        codes = {r["code"] for r in rows if r["code"]}
        found = {p.receipt: p for p in Payment.objects.filter(receipt__in=codes, status="PAID")}
        for r in rows:
            r["paid"] = found.get(r["code"])
    section = "visits" if visits else "orders"
    return render(request, "control/orders.html", _ctx(request, section, rows=rows, tab=tab, visits=visits))


def recount_pool(pid):
    """Units taken on a shared lorry = confirmed, paid and collected shares (as the land page does)."""
    pool = Doc.objects.filter(coll="pools", key=pid).first()
    if not pool:
        return
    x = dict(pool.data or {})
    q = 0
    for o in Doc.objects.filter(coll="orders"):
        o = o.data or {}
        if o.get("poolId") == pid and o.get("status") in ("confirmed", "paid", "collected"):
            try:
                q += int(float(o.get("qty") or 0))
            except (TypeError, ValueError):
                pass
    cap = int(float(x.get("capacity") or 0))
    old = (x.get("reserved"), x.get("status"))
    x["reserved"] = q
    if x.get("status") == "open" and cap and q >= cap:
        x["status"] = "full"
    elif x.get("status") == "full" and q < cap:
        x["status"] = "open"
    if (x.get("reserved"), x.get("status")) != old:
        pool.data = x
        pool.save()


# --- Payments ------------------------------------------------------------------------------
@team_only
def payments(request):
    q, status = request.GET.get("q", "").strip(), request.GET.get("status", "")
    qs = Payment.objects.all()
    if status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(reference__icontains=q) | Q(receipt__icontains=q) | Q(phone__icontains=q))
    return render(request, "control/payments.html", _ctx(request, "payments", rows=qs[:300], q=q, status=status))


# --- Site details --------------------------------------------------------------------------
@team_only
def site(request):
    doc, _ = Doc.objects.get_or_create(coll="site", key="info")
    data = dict(doc.data or {})
    if request.method == "POST":
        for k, label, typ in SITE_FIELDS:
            data[k] = request.POST.get(k, "").strip()
        f = request.FILES.get("logo")
        if f:
            ctype = (f.content_type or "").split(";")[0].lower()
            if ctype in IMAGE_TYPES and f.size <= MAX_UPLOAD:
                key = secrets.token_hex(16)
                f.name = key + IMAGE_TYPES[ctype]
                Asset.objects.create(key=key, file=f, content_type=ctype)
                data["logo"] = key
            else:
                messages.error(request, "The logo must be a JPEG, PNG, WebP or GIF under 10 MB.")
        if request.POST.get("default_logo"):
            data["logo"] = ""
        if data.get("payLink") and not data["payLink"].startswith("https://"):
            messages.warning(request, "The payment link must start with https://, so the Pay now button stays hidden.")
        doc.data = data
        doc.save()
        messages.success(request, "Business details saved.")
        return redirect("/control/site/")
    fields = [{"key": k, "label": label, "type": typ, "value": data.get(k, "")} for k, label, typ in SITE_FIELDS]
    return render(request, "control/site.html", _ctx(request, "site", fields=fields, data=data))


# --- Team ----------------------------------------------------------------------------------
@team_only
def team(request):
    User = get_user_model()
    if request.method == "POST":
        what = request.POST.get("do")
        if what == "add":
            name, pw = request.POST.get("username", "").strip(), request.POST.get("password", "")
            if not name or len(pw) < 8:
                messages.error(request, "Give a username and a password of at least 8 characters.")
            elif User.objects.filter(username__iexact=name).exists():
                messages.error(request, "That username is taken.")
            else:
                User.objects.create_user(name, password=pw, is_staff=True,
                                         first_name=request.POST.get("first_name", "").strip()[:150])
                messages.success(request, f"{name} can now sign in.")
        elif what in ("block", "unblock"):
            u = User.objects.filter(pk=request.POST.get("id")).first()
            if u and u != request.user and not (u.is_superuser and not request.user.is_superuser):
                u.is_active = what == "unblock"
                u.save(update_fields=["is_active"])
                messages.success(request, f"{u.username} {'can sign in again' if u.is_active else 'can no longer sign in'}.")
        return redirect("/control/team/")
    return render(request, "control/team.html", _ctx(
        request, "team", users=User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)).order_by("username")))


# --- Members (sellers, farmers, buyers) ------------------------------------------------------
@team_only
def members(request):
    from members.models import Profile
    User = get_user_model()
    if request.method == "POST":
        u = User.objects.filter(pk=request.POST.get("id"), is_staff=False, is_superuser=False).first()
        what = request.POST.get("do")
        if u and what in ("block", "unblock"):
            u.is_active = what == "unblock"
            u.save(update_fields=["is_active"])
            messages.success(request, f"{u.get_full_name() or u.username} {'can log in again' if u.is_active else 'can no longer log in'}.")
        elif u and what == "reset":
            pw = request.POST.get("password", "")
            if len(pw) < 8:
                messages.error(request, "The new password must have at least 8 characters.")
            else:
                u.set_password(pw)
                u.save()
                messages.success(request, f"Password reset for {u.get_full_name() or u.username}. Tell them the new one.")
        return redirect(request.get_full_path())
    q, role = request.GET.get("q", "").strip(), request.GET.get("role", "")
    qs = Profile.objects.select_related("user").order_by("-created")
    if role:
        qs = qs.filter(role=role)
    if q:
        qs = qs.filter(Q(phone__icontains=q.lstrip("0")) | Q(user__first_name__icontains=q))
    owners = {}
    for d in Doc.objects.filter(coll__in=["listings", "produce"]):
        o = (d.data or {}).get("owner")
        if o:
            owners[o] = owners.get(o, 0) + 1
    rows = [{"p": p, "posts": owners.get(p.user_id, 0), "local": "0" + p.phone[3:]} for p in qs[:500]]
    return render(request, "control/members.html", _ctx(request, "members", rows=rows, q=q, role=role,
                                                         roles=Profile.ROLES))
