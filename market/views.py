"""Simple pages, one job each, easy for anyone (also older people) to use:

    /land/               land for sale and lease       /land/<id>/        one plot
    /produce/            farm produce                  /produce/<id>/     order it
    /lorries/            shared lorries                /lorries/<id>/     join a lorry
    /transport/          register a lorry or pickup for deliveries

Orders are saved straight to the team's desk (the control panel). No account is needed: a
name and phone number are enough. If the buyer is logged in, their details are filled in.
"""
import json
import re
import secrets
import string
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, urlencode

from django.conf import settings
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.utils import timezone

from pay.mpesa import format_phone
from store.models import Doc

LAND_CHECKS = [("visit", "Site visit", "Our team walked the land and found the beacons."),
               ("search", "Official search", "The land registry search matches the seller."),
               ("docs", "Documents checked", "We saw the title, survey map and rates clearance in original."),
               ("kyc", "Seller's ID checked", "The seller's ID and KRA PIN match the owner.")]
POOL_STATUS = {"asked": "Waiting for the lorry owner", "open": "Filling up", "full": "Full", "loading": "Loading now",
               "road": "On the road", "delivered": "Delivered", "declined": "Lorry owner said no"}
TIERS = {1: "Starter", 2: "Trader", 3: "Wholesale"}
BUYERS = [("home", "Me or my family"), ("school", "A school"), ("super", "A supermarket"),
          ("hotel", "A hotel or restaurant"), ("inst", "An institution (hospital, prison, college)"),
          ("trader", "A trader or market seller"), ("shop", "A shop or kiosk")]
BIG = {"school", "super", "hotel", "inst", "trader"}
OFTEN = ["Just this once", "Every week", "Every 2 weeks", "Every month", "Every school term"]
PAY = ["M-Pesa on delivery", "M-Pesa before dispatch", "Cash on delivery", "Invoice or LPO"]
VEHICLES = ["Pickup (up to 1 tonne)", "Canter (3 to 5 tonnes)", "Lorry (7 to 10 tonnes)",
            "Truck (14 tonnes and more)", "Tipper", "Refrigerated truck"]


# --- helpers -----------------------------------------------------------------------------------
def _site():
    d = Doc.objects.filter(coll="site", key="info").first()
    return (d.data if d else None) or {}


def _counties():
    try:
        loc = json.loads((Path(settings.BASE_DIR) / "locations.json").read_text(encoding="utf-8"))
        return sorted(c[0] for c in loc["c"])
    except (OSError, ValueError, KeyError):
        return []


def _int(v, default=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _kes(v):
    n = _int(v, None)
    return f"KES {n:,}" if n is not None else ""


def _photos(x):
    out = []
    for p in (x or {}).get("photos") or []:
        k = p.get("id") if isinstance(p, dict) else p
        if k:
            out.append(f"/_blob/{k}")
    return out


def _new_id():
    return "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(20))


def _now_ms():
    return int(timezone.now().timestamp() * 1000)


def _wa(phone, text=""):
    p = format_phone(str(phone or ""))
    return f"https://wa.me/{p}" + (f"?text={quote(text)}" if text else "") if p else ""


def _me(request):
    """Name and phone of the logged-in member, to fill in forms."""
    if not request.user.is_authenticated or request.user.is_staff:
        return {"name": "", "phone": ""}
    u = request.user.username
    return {"name": request.user.get_full_name(), "phone": "0" + u[3:] if u.startswith("254") else u}


def _when(d):
    """'Leaves tomorrow', 'Leaves Friday 26 December (in 4 days)'."""
    try:
        day = datetime.strptime(str(d), "%Y-%m-%d").date()
    except ValueError:
        return "Date to be set"
    n = (day - timezone.localdate()).days
    if n < 0:
        return "Leaving soon"
    if n == 0:
        return "Leaves today"
    if n == 1:
        return "Leaves tomorrow"
    return f"Leaves {day:%A} {day.day} {day:%B} (in {n} days)"


def _check_contact(form, errors):
    if not form.get("name"):
        errors.append("Write your name.")
    if not format_phone(form.get("phone", "")):
        errors.append("Write a correct phone number, like 0712 345 678.")


def _point(post, p):
    from .near import read_point
    return read_point(post, p)


def _map():
    from .near import map_ctx
    return map_ctx()


def _pay_ref(okey):
    return "ORD-" + okey.upper()


def _help(text=""):
    s = _site()
    phone = s.get("phone", "")
    return {"help_phone": phone, "help_wa": _wa(phone, text or "Hello, I need help on the website.")}


# --- land --------------------------------------------------------------------------------------
def _land(d):
    x = d.data or {}
    checks = x.get("checks") or {}
    size = x.get("size")
    return {"id": d.key, "x": x, "photos": _photos(x), "price": _kes(x.get("price")),
            "per": x.get("basis", "") if "per" in str(x.get("basis", "")) else "",
            "size": f"{size} {x.get('unit') or 'acres'}" if size else "",
            "kind": "For lease" if x.get("kind") == "lease" else "For sale",
            "where": ", ".join(p for p in (x.get("area"), x.get("ward"), x.get("county")) if p),
            "verified": x.get("review") == "verified" or all(checks.get(k) for k, *_ in LAND_CHECKS),
            "checks": [(lab, why, bool(checks.get(k))) for k, lab, why in LAND_CHECKS],
            "sold": x.get("status") in ("sold", "leased"), "reserved": x.get("status") == "reserved"}


def _live_land():
    return [d for d in Doc.objects.filter(coll="listings") if (d.data or {}).get("review") != "pending"]


def land_list(request):
    g = request.GET
    kind, county, q = g.get("kind", ""), g.get("county", ""), g.get("q", "").strip()
    verified, maxp, sort = g.get("verified") == "1", _int(g.get("max"), 0), g.get("sort", "")
    rows = []
    for d in _live_land():
        x = d.data or {}
        if kind in ("sale", "lease") and (x.get("kind") or "sale") != kind:
            continue
        if county and x.get("county") != county:
            continue
        if q and q.lower() not in json.dumps(x, ensure_ascii=False).lower():
            continue
        r = _land(d)
        if verified and not r["verified"]:
            continue
        if maxp and _int(x.get("price"), 0) > maxp:
            continue
        rows.append(r)
    key = {"cheap": lambda r: _int(r["x"].get("price"), 0), "dear": lambda r: -_int(r["x"].get("price"), 0)}.get(
        sort, lambda r: (r["sold"], not r["verified"], not r["x"].get("featured"), -_int(r["x"].get("created"))))
    rows.sort(key=key)
    page = Paginator(rows, 12).get_page(g.get("page"))
    keep = {k: v for k, v in g.items() if k != "page" and v}
    return render(request, "market/land_list.html", {
        "page": page, "total": len(rows), "kind": kind, "county": county, "q": q, "verified": verified,
        "max": maxp, "sort": sort, "counties": _counties(), "keep": urlencode(keep), **_help(),
        "prices": [(500000, "KES 500,000"), (1000000, "KES 1 million"), (3000000, "KES 3 million"),
                   (10000000, "KES 10 million"), (50000000, "KES 50 million")]})


def land_detail(request, key):
    d = Doc.objects.filter(coll="listings", key=key).first()
    if not d or ((d.data or {}).get("review") == "pending" and not request.user.is_staff):
        raise Http404
    r = _land(d)
    x = r["x"]
    s = _site()
    text = f"Hello, I am interested in the land {x.get('title', '')} (ref {x.get('ref', '')}). Is it still available?"
    facts = [(lab, v) for lab, v in [
        ("Price", f"{r['price']} {r['per']}".strip()), ("Size", r["size"]), ("For", r["kind"].replace("For ", "").capitalize()),
        ("County", x.get("county")), ("Constituency", x.get("constituency")), ("Ward", x.get("ward")),
        ("Town or area", x.get("area")), ("Landmark", x.get("landmark")),
        ("Distance to tarmac", f"{x['tarmac']} km" if x.get("tarmac") not in (None, "") else ""),
        ("Title deed", x.get("deed")), ("Tenure", x.get("tenure")), ("Good for", x.get("use")),
        ("Reference", x.get("ref"))] if v]
    similar = [_land(o) for o in _live_land() if o.key != key and (o.data or {}).get("county") == x.get("county")][:3]
    from . import geo
    pt = geo.of(x)
    return render(request, "market/land_detail.html", {
        "pt": pt, "directions": geo.directions(pt),
        "pins": json.dumps([{"lat": pt[0], "lng": pt[1], "label": x.get("title", ""), "c": "#6d4c41", "t": "🏡"}]) if pt else "",
        **_map(),
        "r": r, "x": x, "facts": facts, "similar": similar, "vfee": _int(s.get("vfee"), 1000),
        **_help(text), "wa": _wa(s.get("phone"), text)})


# --- produce -----------------------------------------------------------------------------------
def _produce(d):
    from store.views import produce_art
    x = d.data or {}
    return {"id": d.key, "x": x, "photos": _photos(x), "art": produce_art(x.get("crop")),
            "name": " ".join(p for p in (x.get("crop"), x.get("variety")) if p),
            "price": _int(x.get("price")), "dprice": _int(x.get("dprice")) or _int(x.get("price")),
            "where": ", ".join(p for p in (x.get("area"), x.get("county")) if p),
            "soldout": x.get("status") == "soldout"}


def _live_produce():
    return [d for d in Doc.objects.filter(coll="produce") if (d.data or {}).get("review") != "pending"]


def produce_list(request):
    crop, county = request.GET.get("crop", ""), request.GET.get("county", "")
    all_rows = [_produce(d) for d in _live_produce()]
    crops = sorted({(r["x"].get("crop") or "").strip() for r in all_rows if r["x"].get("crop")})
    rows = [r for r in all_rows if (not crop or r["x"].get("crop") == crop) and (not county or r["x"].get("county") == county)]
    rows.sort(key=lambda r: (r["soldout"], not r["photos"], -_int(r["x"].get("created"))))
    open_pools = sum(1 for p in Doc.objects.filter(coll="pools") if (p.data or {}).get("status", "open") == "open")
    return render(request, "market/produce_list.html", {
        "rows": rows, "crops": crops, "crop": crop, "county": county, "counties": _counties(),
        "open_pools": open_pools, **_help()})


def produce_order(request, key):
    d = Doc.objects.filter(coll="produce", key=key).first()
    if not d or (d.data or {}).get("review") == "pending":
        raise Http404
    f = _produce(d)
    x = f["x"]
    me = _me(request)
    form = {"qty": str(_int(x.get("min"), 1) or 1), "mode": "deliver", "county": "", "place": "", "date": "",
            "btype": "home", "org": "", "often": OFTEN[0], "pay": PAY[0], "name": me["name"], "phone": me["phone"],
            "note": ""}
    errors = []
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip()[:200] for k in form}
        qty = _int(form["qty"])
        if qty < 1:
            errors.append("Write how many you want.")
        elif _int(x.get("min")) and qty < _int(x.get("min")):
            errors.append(f"The smallest order is {x['min']} {x.get('unit', '')}.")
        if f["soldout"]:
            errors.append("Sorry, this is sold out right now.")
        if form["mode"] not in ("deliver", "stage"):
            form["mode"] = "deliver"
        if not form["county"]:
            errors.append("Choose your county.")
        if not form["place"]:
            errors.append("Write where we should bring it." if form["mode"] == "deliver" else "Write the stage or market where you will collect it.")
        if form["btype"] not in dict(BUYERS):
            form["btype"] = "home"
        if form["btype"] in BIG and not form["org"]:
            errors.append("Write the name of the school, shop or business.")
        _check_contact(form, errors)
        if not errors:
            each = f["dprice"] if form["mode"] == "stage" else f["price"]
            okey = _new_id()
            Doc.objects.create(coll="orders", key=okey, data={
                "kind": "basket", "items": [{"id": key, "crop": x.get("crop", ""), "variety": x.get("variety", ""),
                                             "unit": x.get("unit", ""), "qty": qty, "price": each}],
                "total": each * qty, "btype": form["btype"], "org": form["org"] if form["btype"] in BIG else "",
                "lpo": "", "mode": form["mode"], "kMode": "stage" if form["mode"] == "stage" else "gate",
                "county": form["county"], "place": form["place"], "date": form["date"], "freq": form["often"],
                "pay": form["pay"], "name": form["name"], "phone": form["phone"], "note": form["note"],
                "owner": request.user.pk if request.user.is_authenticated else None, "source": "produce page", "payRef": _pay_ref(okey),
                "status": "pending", "created": _now_ms()})
            return redirect(f"/produce/{key}/done/?o={okey}")
    pools = [_pool(p) for p in Doc.objects.filter(coll="pools")
             if (p.data or {}).get("status", "open") == "open"
             and ((p.data or {}).get("produceId") == key or ((p.data or {}).get("crop") or "").lower() == (x.get("crop") or "").lower())]
    text = f"Hello, I want to order {f['name']} (ref {x.get('ref', '')})."
    return render(request, "market/produce_order.html", {
        "f": f, "x": x, "form": form, "errors": errors, "buyers": BUYERS, "big": BIG, "often": OFTEN, "pay": PAY,
        "counties": _counties(), "pools": pools, **_help(text)}, status=400 if errors else 200)


def produce_done(request, key):
    d = Doc.objects.filter(coll="produce", key=key).first()
    o = Doc.objects.filter(coll="orders", key=request.GET.get("o", "")).first()
    if not d or not o or (o.data or {}).get("items", [{}])[0].get("id") != key:
        raise Http404
    return render(request, "market/done.html", {
        "title": "Your order is in", "o": o.data, "lines": [
            ("What", f"{o.data['items'][0]['qty']} {o.data['items'][0]['unit']} {_produce(d)['name']}"),
            ("Total", _kes(o.data.get("total"))),
            ("Where", ("Collect at " if o.data.get("mode") == "stage" else "Bring to ") + o.data.get("place", "")),
            ("Your phone", o.data.get("phone", ""))],
        "next": "Our team will call you on this phone to confirm the price, the day and the transport. "
                "You pay when we confirm (M-Pesa or cash).",
        "again": ("/produce/", "Order something else"), "okey": o.key, "num": o.key[:6].upper(), **_help()})


# --- shared lorries ------------------------------------------------------------------------------
def _tier_of(x, q):
    return 3 if q >= _int(x.get("t3"), 50) else 2 if q >= _int(x.get("t2"), 10) else 1


def _price_at(x, t):
    return _int(x.get(f"price{t}")) or _int(x.get("price1"))


def _pool(d):
    x = d.data or {}
    cap = _int(x.get("capacity"))
    res = min(_int(x.get("reserved")), cap) if cap else _int(x.get("reserved"))
    photos = _photos(x)
    if not photos and x.get("produceId"):
        pd = Doc.objects.filter(coll="produce", key=x["produceId"]).first()
        photos = _photos(pd.data if pd else {})
    unit = x.get("unit") or "unit"
    status = x.get("status") or "open"
    if status == "open" and cap and res >= cap:
        status = "full"
    return {"id": d.key, "x": x, "photos": photos, "name": " ".join(p for p in (x.get("crop"), x.get("variety")) if p),
            "cap": cap, "res": res, "left": max(cap - res, 0), "pct": round(100 * res / cap) if cap else 0,
            "status": status, "status_name": POOL_STATUS.get(status, ""),
            "when": _when(x.get("leaves")), "unit": unit,
            "from": ", ".join(p for p in (x.get("fromArea"), x.get("fromWard"), x.get("fromCounty")) if p),
            "drops": [dr for dr in (x.get("drops") or []) if isinstance(dr, dict) and dr.get("name")],
            "tiers": [(TIERS[t], _price_at(x, t), 1 if t == 1 else _int(x.get("t2"), 10) if t == 2 else _int(x.get("t3"), 50))
                      for t in (1, 2, 3)]}


def lorry_list(request):
    rows = [_pool(d) for d in Doc.objects.filter(coll="pools") if (d.data or {}).get("review") != "pending"]
    rows.sort(key=lambda p: (p["status"] != "open", p["x"].get("leaves") or "9999"))
    county = request.GET.get("county", "")
    trucks = _approved_trucks()
    counties = sorted({t["x"].get("county") for t in trucks if t["x"].get("county")})
    if county:
        trucks = [t for t in trucks if t["x"].get("county") == county]
    return render(request, "market/lorry_list.html", {"rows": rows, "mine": bool(_my_trucks(request)), "trucks": trucks,
                                                      "tcounties": counties, "county": county, **_help()})


def lorry_join(request, key):
    d = Doc.objects.filter(coll="pools", key=key).first()
    if not d:
        raise Http404
    p = _pool(d)
    x = p["x"]
    me = _me(request)
    form = {"qty": "1", "drop": p["drops"][0]["name"] if p["drops"] else "", "name": me["name"],
            "phone": me["phone"], "note": ""}
    errors = []
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip()[:200] for k in form}
        qty = _int(form["qty"])
        if p["status"] != "open":
            errors.append("This lorry is not taking more buyers.")
        if qty < 1:
            errors.append("Write how many you want.")
        elif p["cap"] and qty > p["left"]:
            errors.append(f"Only {p['left']} {p['unit']} are left on this lorry.")
        if p["drops"] and form["drop"] not in [dr["name"] for dr in p["drops"]]:
            errors.append("Choose where you will collect.")
        _check_contact(form, errors)
        if not errors:
            t = _tier_of(x, qty)
            okey = _new_id()
            Doc.objects.create(coll="orders", key=okey, data={
                "poolId": key, "qty": qty, "tier": t, "price": _price_at(x, t), "total": _price_at(x, t) * qty,
                "drop": form["drop"], "name": form["name"], "phone": form["phone"], "note": form["note"],
                "owner": request.user.pk if request.user.is_authenticated else None, "source": "lorry page", "payRef": _pay_ref(okey),
                "status": "pending", "created": _now_ms()})
            return redirect(f"/lorries/{key}/done/?o={okey}")
    text = f"Hello, I want to join the {p['name']} lorry (ref {x.get('ref', '')})."
    return render(request, "market/lorry_join.html", {
        "p": p, "x": x, "form": form, "errors": errors, "t2": _int(x.get("t2"), 10), "t3": _int(x.get("t3"), 50),
        "prices": json.dumps({"p1": _price_at(x, 1), "p2": _price_at(x, 2), "p3": _price_at(x, 3),
                              "t2": _int(x.get("t2"), 10), "t3": _int(x.get("t3"), 50)}),
        "coord_wa": _wa(x.get("coordPhone"), text), **_help(text)}, status=400 if errors else 200)


def lorry_done(request, key):
    d = Doc.objects.filter(coll="pools", key=key).first()
    o = Doc.objects.filter(coll="orders", key=request.GET.get("o", "")).first()
    if not d or not o or (o.data or {}).get("poolId") != key:
        raise Http404
    p = _pool(d)
    x = o.data
    asked = p["status"] == "asked"
    return render(request, "market/done.html", {
        "title": "Your lorry request is sent" if asked else "You have joined the lorry", "o": x, "lines": [
            ("What", f"{x['qty']} {p['unit']} {p['name']}"),
            ("Price", f"{_kes(x.get('price'))} each, farm price" if asked else f"{_kes(x.get('price'))} each ({TIERS.get(x.get('tier'), '')} price)"),
            ("Lorry", p["x"].get("truck")),
            ("Total", _kes(x.get("total"))), ("Collect at", x.get("drop") or "We will tell you"),
            ("When", p["when"]), ("Your phone", x.get("phone", ""))],
        "next": ("The lorry owner now looks at your request. When they accept, they set the transport charge and "
                 "the day, and other buyers can join to fill the lorry. We call you before you pay anything.")
        if asked else "Our team will call you to confirm your place and how to pay. "
                      "When the lorry is full it leaves, and we tell you when it reaches your drop-off point.",
        "again": ("/lorries/", "See other lorries"), "okey": o.key, "num": o.key[:6].upper(), **_help()})


# --- transporters --------------------------------------------------------------------------------
def transport(request):
    me = _me(request)
    form = {"name": me["name"], "phone": me["phone"], "type": VEHICLES[1], "cap": "", "plate": "", "county": "",
            "town": "", "routes": "", "days": "", "ins": ""}
    errors, done = [], False
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip()[:200] for k in form}
        _check_contact(form, errors)
        if _int(form["cap"]) <= 0:
            errors.append("Write how many tonnes your vehicle carries.")
        if not form["county"]:
            errors.append("Choose the county where you are based.")
        if not form["routes"]:
            errors.append("Write the routes you can drive.")
        if not request.POST.get("agree"):
            errors.append("Tick the box to agree that we check your papers.")
        if not errors:
            Doc.objects.create(coll="transporters", key=_new_id(), data={
                "name": form["name"], "phone": form["phone"], "type": form["type"], "cap": _int(form["cap"]),
                "plate": form["plate"].upper(), "county": form["county"], "town": form["town"],
                "routes": form["routes"], "days": form["days"], "ins": bool(form["ins"]), "checks": {},
                "status": "pending", "source": "transport page", "created": _now_ms(), "updated": _now_ms(),
                **_point(request.POST, "at")})
            done = True
    return render(request, "market/transport.html", {
        "form": form, "errors": errors, "done": done, "vehicles": VEHICLES, "counties": _counties(), **_map(), **_help()},
        status=400 if errors else 200)


# --- start a lorry from posted produce; the lorry owner accepts and loads ----------------------
def _approved_trucks():
    out = []
    for d in Doc.objects.filter(coll="transporters"):
        x = d.data or {}
        if x.get("status") == "approved":
            plate = (x.get("plate") or "").upper()
            out.append({"id": d.key, "x": x, "first": (x.get("name") or "Owner").split()[0],
                        "plate": plate, "cap": x.get("cap") or 0, "sample": bool(x.get("sample"))})
    return sorted(out, key=lambda t: (t["x"].get("county") or "", -float(t["cap"] or 0)))


def _kg_per_unit(unit):
    import re
    u = str(unit or "").lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*kg", u)
    if m:
        return float(m.group(1))
    if u.strip() in ("kg", "kgs", "kilo", "kilogram"):
        return 1.0
    if "tonne" in u or u.strip() == "ton":
        return 1000.0
    return None


def _estimate_capacity(tonnes, unit):
    kg = _kg_per_unit(unit)
    try:
        t = float(tonnes or 0)
    except (TypeError, ValueError):
        t = 0
    return int(t * 1000 // kg) if kg and t else 0


def _my_trucks(request):
    """Transporters whose phone is the logged-in member's phone."""
    if not request.user.is_authenticated or request.user.is_staff:
        return []
    me = request.user.username
    return [d.key for d in Doc.objects.filter(coll="transporters")
            if format_phone(str((d.data or {}).get("phone") or "")) == me]


def _can_drive(request, x):
    """The lorry owner (logged in, or with the private link) or the team."""
    if request.user.is_staff:
        return True
    k = request.GET.get("k") or request.POST.get("k") or ""
    if k and x.get("ownerKey") and secrets.compare_digest(k, x["ownerKey"]):
        return True
    return bool(x.get("truckId")) and x["truckId"] in _my_trucks(request)


def lorry_start(request):
    produce = [_produce(d) for d in _live_produce()]
    produce = [f for f in produce if not f["soldout"]]
    trucks = _approved_trucks()
    me = _me(request)
    form = {"produce": request.GET.get("produce", ""), "truck": request.GET.get("truck", ""), "qty": "1", "drop": "", "dropWhere": "",
            "date": "", "name": me["name"], "phone": me["phone"], "note": ""}
    errors = []
    if request.method == "POST":
        form = {k: request.POST.get(k, "").strip()[:200] for k in form}
        f = next((f for f in produce if f["id"] == form["produce"]), None)
        t = next((t for t in trucks if t["id"] == form["truck"]), None)
        qty = _int(form["qty"])
        if not f:
            errors.append("Choose the produce to load.")
        if not t:
            errors.append("Choose a lorry.")
        if qty < 1:
            errors.append("Write how many you want for yourself.")
        if not form["drop"]:
            errors.append("Write the town or stage where the lorry should drop it.")
        _check_contact(form, errors)
        if not errors:
            x, tx = f["x"], t["x"]
            key, okey = _new_id(), _new_id()
            price = f["price"]
            Doc.objects.create(coll="pools", key=key, data={
                "crop": x.get("crop", ""), "variety": x.get("variety", ""), "produceId": f["id"], "unit": x.get("unit", ""),
                "capacity": _estimate_capacity(tx.get("cap"), x.get("unit")), "reserved": 0,
                "price1": price, "price2": price, "price3": price, "t2": 10, "t3": 50, "farmPrice": price,
                "fromCounty": x.get("county", ""), "fromCon": x.get("constituency", ""), "fromWard": x.get("ward", ""),
                "fromArea": x.get("area", ""), "leaves": form["date"],
                "drops": [{"name": form["drop"], "where": form["dropWhere"], "time": ""}],
                "truckId": t["id"], "truck": " ".join(p for p in (tx.get("type"), tx.get("plate")) if p),
                "truckName": tx.get("name", ""), "truckPhone": tx.get("phone", ""),
                "sellerName": x.get("name", ""), "sellerPhone": x.get("phone", ""),
                "startedBy": form["name"], "startedPhone": form["phone"], "ownerKey": secrets.token_urlsafe(18),
                "ref": "T" + key[:5].upper(), "status": "asked", "review": "pending", "source": "start page",
                "created": _now_ms()})
            Doc.objects.create(coll="orders", key=okey, data={
                "poolId": key, "qty": qty, "tier": 1, "price": price, "total": price * qty, "drop": form["drop"],
                "name": form["name"], "phone": form["phone"], "note": form["note"], "starter": True,
                "owner": request.user.pk if request.user.is_authenticated else None, "source": "start page",
                "payRef": _pay_ref(okey), "status": "pending", "created": _now_ms()})
            return redirect(f"/lorries/{key}/done/?o={okey}")
    return render(request, "market/lorry_start.html", {
        "produce": produce, "trucks": trucks, "form": form, "errors": errors, **_help()},
        status=400 if errors else 200)


def lorry_owner(request, key):
    d = Doc.objects.filter(coll="pools", key=key).first()
    if not d:
        raise Http404
    x = dict(d.data or {})
    if not _can_drive(request, x):
        return redirect(f"/account/login/?next=/lorries/{key}/owner/")
    k = request.GET.get("k") or request.POST.get("k") or ""
    back = f"/lorries/{key}/owner/" + (f"?k={quote(k)}" if k else "")
    errors = []
    if request.method == "POST":
        what = request.POST.get("do", "")
        now = _now_ms()
        if what == "accept" and x.get("status") in ("asked", "declined"):
            cap, charge, off = _int(request.POST.get("capacity")), _int(request.POST.get("charge"), -1), _int(request.POST.get("off"))
            if cap < 1:
                errors.append("Write how many units the lorry can carry.")
            if charge < 0:
                errors.append("Write your transport charge for each unit (write 0 if it is included).")
            if not request.POST.get("leaves"):
                errors.append("Choose the day the lorry leaves.")
            if not errors:
                p1 = _int(x.get("farmPrice") or x.get("price1")) + charge
                x.update({"capacity": cap, "charge": charge, "price1": p1, "price2": max(p1 - off, 0),
                          "price3": max(p1 - 2 * off, 0), "leaves": request.POST.get("leaves")[:10],
                          "coordName": x.get("truckName", ""), "coordPhone": x.get("truckPhone", ""),
                          "status": "open", "review": "approved", "acceptedAt": now})
                for o in Doc.objects.filter(coll="orders"):
                    od = o.data or {}
                    if od.get("poolId") == key and od.get("tier") == 1:
                        q = _int(od.get("qty"))
                        t = _tier_of(x, q)
                        o.data = {**od, "tier": t, "price": _price_at(x, t), "total": _price_at(x, t) * q}
                        o.save()
        elif what == "decline" and x.get("status") == "asked":
            x.update({"status": "declined", "declinedAt": now})
        elif what in ("loading", "road", "delivered", "open") and x.get("status") in ("open", "full", "loading", "road"):
            x["status"] = what
            x[what + "At"] = now
        elif what in ("confirmed", "cancelled") and request.POST.get("order"):
            o = Doc.objects.filter(coll="orders", key=request.POST["order"]).first()
            if o and (o.data or {}).get("poolId") == key:
                o.data = {**o.data, "status": what, "updated": now}
                o.save()
                from control.views import recount_pool
                d.data = x
                d.save()
                recount_pool(key)
                return redirect(back)
        if not errors:
            x["updated"] = now
            d.data = x
            d.save()
            return redirect(back)
    p = _pool(d)
    buyers = []
    for o in Doc.objects.filter(coll="orders"):
        od = o.data or {}
        if od.get("poolId") == key:
            buyers.append({"id": o.key, **od, "wa": _wa(od.get("phone"))})
    buyers.sort(key=lambda b: b.get("created") or 0)
    truck = Doc.objects.filter(coll="transporters", key=x.get("truckId") or "-").first()
    est = _estimate_capacity((truck.data or {}).get("cap") if truck else 0, x.get("unit"))
    owner_link = request.build_absolute_uri(f"/lorries/{key}/owner/?k={x.get('ownerKey', '')}")
    accept_msg = (f"Hello {x.get('sellerName') or ''}, your {p['name']} is going on a lorry ({x.get('truck', '')}), "
                  f"leaving {x.get('leaves') or 'soon'}. Please have {p['res'] or 'the'} {p['unit']} ready for loading.")
    return render(request, "market/lorry_owner.html", {
        "p": p, "x": x, "buyers": buyers, "errors": errors, "k": k, "est": x.get("capacity") or est,
        "taken": sum(_int(b.get("qty")) for b in buyers if b.get("status") in ("confirmed", "paid", "collected")),
        "waiting": sum(_int(b.get("qty")) for b in buyers if b.get("status") == "pending"),
        "seller_wa": _wa(x.get("sellerPhone"), accept_msg),
        "owner_wa": _wa(x.get("truckPhone"), f"Hello {x.get('truckName') or ''}, a buyer wants your lorry to carry "
                                              f"{p['name']} from {p['from']}. Open this to accept or say no: {owner_link}")
        if request.user.is_staff else "", **_help()}, status=400 if errors else 200)


def lorry_mine(request):
    trucks = _my_trucks(request)
    if not request.user.is_authenticated:
        return redirect("/account/login/?next=/lorries/mine/")
    rows = [_pool(d) for d in Doc.objects.filter(coll="pools") if (d.data or {}).get("truckId") in trucks]
    rows.sort(key=lambda p: (p["status"] not in ("asked", "open", "full", "loading"), -_int(p["x"].get("created"))))
    from .near import my_trips
    my = [{"id": d.key, "x": d.data or {}} for d in Doc.objects.filter(coll="transporters", key__in=trucks)]
    return render(request, "market/lorry_mine.html", {"rows": rows, "is_owner": bool(trucks), "trips": my_trips(request),
                                                      "my": my, "posted": request.GET.get("posted"),
                                                      "here": request.GET.get("here"), **_map(), **_help()})


# --- check an order and pay for it ---------------------------------------------------------------
ORDER_STEPS = {"pending": 0, "confirmed": 1, "paid": 2, "road": 3, "loading": 3, "delivered": 4, "collected": 4}


def _describe(o):
    """What, where, total and the next step of an order, in plain words."""
    x = o.data or {}
    pool = Doc.objects.filter(coll="pools", key=x.get("poolId") or "-").first()
    pd = (pool.data if pool else None) or {}
    if x.get("poolId"):
        what = f"{x.get('qty')} {pd.get('unit', '')} {' '.join(p for p in (pd.get('crop'), pd.get('variety')) if p)} on a shared lorry"
        where = f"Collect at {x.get('drop')}" if x.get("drop") else ""
        lorry = pd.get("status", "")
    elif x.get("kind") == "basket":
        it = (x.get("items") or [{}])[0]
        what = ", ".join(f"{i.get('qty')} {i.get('unit', '')} {i.get('crop', '')} {i.get('variety', '')}".strip()
                         for i in x.get("items") or [])
        where = ("Collect at " if x.get("mode") == "stage" else "Bring to ") + (x.get("place") or "")
        lorry = ""
    else:
        return None
    status = x.get("status") or "pending"
    paid = bool(x.get("paid")) or status in ("paid", "collected")
    step = ORDER_STEPS.get(status, 0)
    if paid:
        step = max(step, 2)
    if lorry in ("loading", "road", "delivered") and step >= 2:
        step = max(step, {"loading": 3, "road": 3, "delivered": 4}[lorry])
    total = _int(x.get("total"))
    can_pay = status == "confirmed" and not paid and total > 0 and pd.get("status") != "asked"
    return {"key": o.key, "x": x, "num": o.key[:6].upper(), "what": what, "where": where, "total": _kes(total),
            "status": status, "paid": paid, "step": step, "cancelled": status == "cancelled",
            "lorry": POOL_STATUS.get(lorry, "") if lorry else "", "lorry_when": _when(pd.get("leaves")) if pool else "",
            "truck": pd.get("truck", ""), "waiting_owner": pd.get("status") == "asked",
            "pay_url": f"/pay/?{urlencode({'amount': total, 'ref': x.get('payRef') or _pay_ref(o.key)})}" if can_pay else ""}


def order_page(request, key):
    o = Doc.objects.filter(coll="orders", key=key).first()
    info = _describe(o) if o else None
    if not info:
        raise Http404
    if info["pay_url"] and not (o.data or {}).get("payRef"):     # orders saved before payRef existed
        o.data = {**o.data, "payRef": _pay_ref(o.key)}
        o.save()
    return render(request, "market/order.html", {"o": info, **_help(
        f"Hello, I am asking about my order number {info['num']}.")})


def order_find(request):
    num = re.sub(r"[^A-Za-z0-9]", "", request.GET.get("num", "")).lower()[:6]
    phone = format_phone(request.GET.get("phone", ""))
    error = ""
    if request.GET:
        if len(num) < 6 or not phone:
            error = "Write your order number (6 letters and numbers) and your phone number."
        else:
            for o in Doc.objects.filter(coll="orders", key__startswith=num):
                if format_phone(str((o.data or {}).get("phone") or "")) == phone and _describe(o):
                    return redirect(f"/orders/{o.key}/")
            error = "We could not find that order. Check the number, or call us."
    mine = []
    if request.user.is_authenticated and not request.user.is_staff:
        for o in Doc.objects.filter(coll="orders"):
            x = o.data or {}
            if (x.get("owner") == request.user.pk or format_phone(str(x.get("phone") or "")) == request.user.username):
                d = _describe(o)
                if d:
                    mine.append(d)
        mine.sort(key=lambda d: -_int(d["x"].get("created")))
    return render(request, "market/order_find.html", {"error": error, "num": request.GET.get("num", ""),
                                                      "phone": request.GET.get("phone", ""), "mine": mine, **_help()},
                  status=400 if error else 200)


# --- map files (served by Django so no static-files setup is needed) ------------------------------
VENDOR = {"leaflet.js": "application/javascript", "leaflet.css": "text/css", "where.js": "application/javascript"}


def map_file(request, name):
    if name not in VENDOR:
        raise Http404
    r = FileResponse(open(Path(__file__).resolve().parent / "vendor" / name, "rb"), content_type=VENDOR[name])
    r["Cache-Control"] = "public, max-age=86400"
    return r
