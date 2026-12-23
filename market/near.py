"""Near me: farmers, lorries, empty and incoming lorries, produce and land within a radius.

Farmers choose to be listed. Their exact spot is never shown: other people see the distance and a
pin rounded to about 500 m. Phone numbers are shown to logged-in members only.
"""
import json

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone

from pay.mpesa import format_phone
from store.models import Doc

from . import geo
from .views import _help, _int, _kes, _my_trucks, _new_id, _now_ms, _photos, _wa, POOL_STATUS

TRIP_KINDS = {"empty": "Empty lorry looking for a load", "incoming": "Lorry with space on the way"}


def map_ctx():
    return {"county_centres_json": json.dumps({k: list(v) for k, v in geo.COUNTY_CENTRES.items()}),
            "markets": geo.MARKETS}


def read_point(post, p):
    """The point a picker named p posted, as fields to store (lat, lng, acc, how, spot)."""
    pt = geo.point(post.get(f"{p}_lat"), post.get(f"{p}_lng"))
    if not pt:
        return {}
    acc = geo.num(post.get(f"{p}_acc"))
    return {"lat": pt[0], "lng": pt[1], "acc": int(acc) if acc is not None and acc < 100000 else None,
            "how": (post.get(f"{p}_how") or "pin")[:10], "spot": (post.get(f"{p}_place") or "").strip()[:120]}


def prefixed(d, prefix):
    """{'lat':..} -> {'fromLat':..} for trips."""
    return {prefix + k[0].upper() + k[1:]: v for k, v in d.items()}


def _local(phone):
    p = format_phone(str(phone or ""))
    return "0" + p[3:] if p else str(phone or "")


# --- my farm on the map -----------------------------------------------------------------------
@login_required(login_url="/account/login/")
def farmer_me(request):
    key = f"u{request.user.pk}"
    d = Doc.objects.filter(coll="farmers", key=key).first()
    x = dict((d.data if d else None) or {})
    errors = []
    if request.method == "POST":
        pt = read_point(request.POST, "at")
        x.update({"name": (request.POST.get("name") or "").strip()[:80], "crops": (request.POST.get("crops") or "").strip()[:200],
                  "about": (request.POST.get("about") or "").strip()[:500], "county": request.POST.get("county", "")[:40],
                  "show": bool(request.POST.get("show")), "owner": request.user.pk,
                  "phone": _local(request.user.username), "updated": _now_ms()})
        if pt:
            x.update(pt)
        if not x.get("name"):
            errors.append("Write your name.")
        if not geo.of(x):
            errors.append("Put your farm on the map: press “Use my location now” at the farm, or search and drag the pin.")
        if not errors:
            x.setdefault("created", _now_ms())
            Doc.objects.update_or_create(coll="farmers", key=key, defaults={"data": x})
            return redirect("/near/?what=farmers")
    if not x.get("name"):
        x["name"] = request.user.get_full_name()
    return render(request, "market/farmer_me.html", {"x": x, "errors": errors, "counties": sorted(geo.COUNTY_CENTRES),
                                                     **map_ctx(), **_help()}, status=400 if errors else 200)


# --- near me ---------------------------------------------------------------------------------
def near(request):
    g = request.GET
    what = g.get("what") if g.get("what") in ("all", "farmers", "lorries", "produce", "land") else "all"
    r = _int(g.get("r"), 25)
    r = r if r in geo.RADII else 25
    me = geo.point(g.get("lat"), g.get("lng"))
    exact = bool(me)
    county = g.get("county", "")
    mine = None
    if not me and request.user.is_authenticated:
        mine = Doc.objects.filter(coll="farmers", key=f"u{request.user.pk}").first()
        if mine and geo.of(mine.data or {}):
            me, exact = geo.of(mine.data), True
    if not me and county in geo.COUNTY_CENTRES:
        me = geo.COUNTY_CENTRES[county]
    logged = request.user.is_authenticated
    out = {"farmers": [], "lorries": [], "trips": [], "produce": [], "land": []}
    pins = []
    if me:
        if what in ("all", "farmers"):
            for d in Doc.objects.filter(coll="farmers"):
                x = d.data or {}
                if not x.get("show") or (request.user.is_authenticated and x.get("owner") == request.user.pk):
                    continue
                spot = geo.blur(geo.of(x))                 # never measure from the exact farm
                dist = geo.km(me, spot)
                if dist is None or dist > r:
                    continue
                out["farmers"].append({"x": x, "d": dist, "away": "under 1 km away" if dist < 1 else geo.say_km(dist), "first": (x.get("name") or "Farmer").split()[0],
                                       "wa": _wa(x.get("phone"), f"Hello {x.get('name', '')}, I found you on Shamba Yetu (farmers near me).") if logged else "",
                                       "phone": x.get("phone") if logged else ""})
                pins.append({"lat": spot[0], "lng": spot[1], "label": f"{x.get('name', 'Farmer')}: {x.get('crops', '')}"[:60],
                             "link": "#farmers", "c": "#11823b", "t": "🧑🏾‍🌾"})
        if what in ("all", "lorries"):
            today = timezone.localdate().isoformat()
            for d in Doc.objects.filter(coll="trips"):
                x = d.data or {}
                if x.get("status") != "open" or (x.get("date") or "9999") < today:
                    continue
                a, b = geo.of(x, "from"), geo.of(x, "to")
                da, db = geo.km(me, a), geo.km(me, b)
                near_end = min(v for v in (da, db) if v is not None) if (da is not None or db is not None) else None
                if near_end is None or near_end > r:
                    continue
                truck = Doc.objects.filter(coll="transporters", key=x.get("truckId") or "-").first()
                t = (truck.data if truck else None) or {}
                out["trips"].append({"id": d.key, "x": x, "t": t, "kind": TRIP_KINDS.get(x.get("kind"), ""),
                                     "d": near_end, "away": geo.say_km(near_end),
                                     "which": "starts near you" if da is not None and da <= r else "goes near you",
                                     "wa": _wa(t.get("phone"), f"Hello, I saw your {('empty lorry' if x.get('kind') == 'empty' else 'lorry')} "
                                                              f"from {x.get('fromSpot', '')} to {x.get('toSpot', '')} on Shamba Yetu.") if logged else "",
                                     "phone": t.get("phone") if logged else ""})
                if a:
                    pins.append({"lat": a[0], "lng": a[1], "toLat": b[0] if b else None, "toLng": b[1] if b else None,
                                 "label": f"{t.get('plate', 'Lorry')}: {x.get('fromSpot', '')} → {x.get('toSpot', '')}",
                                 "link": "#lorries", "c": "#e08a00" if x.get("kind") == "empty" else "#1565c0", "t": "🚚"})
            for d in Doc.objects.filter(coll="transporters"):
                x = d.data or {}
                if x.get("status") != "approved":
                    continue
                pt, ok = geo.place_of(x)
                dist = geo.km(me, pt)
                if dist is None or dist > r:
                    continue
                out["lorries"].append({"id": d.key, "x": x, "d": dist, "away": geo.say_km(dist), "exact": ok,
                                       "first": (x.get("name") or "Owner").split()[0],
                                       "seen": x.get("seen"), "phone": x.get("phone") if logged else "",
                                       "wa": _wa(x.get("phone"), "Hello, I found your lorry on Shamba Yetu.") if logged else ""})
                if ok:
                    pins.append({"lat": pt[0], "lng": pt[1], "label": f"{x.get('plate', '')} {x.get('type', '')}", "link": "#lorries",
                                 "c": "#111", "t": "🚚"})
        if what in ("all", "produce"):
            for d in Doc.objects.filter(coll="produce"):
                x = d.data or {}
                if x.get("review") == "pending" or x.get("status") == "soldout":
                    continue
                pt, ok = geo.place_of(x)
                dist = geo.km(me, pt)
                if dist is None or dist > r:
                    continue
                out["produce"].append({"id": d.key, "x": x, "d": dist, "away": geo.say_km(dist), "exact": ok,
                                       "photo": (_photos(x) or [""])[0]})
                if ok:
                    pins.append({"lat": pt[0], "lng": pt[1], "label": f"{x.get('crop', '')} · KES {x.get('price', '')}",
                                 "link": f"/produce/{d.key}/", "c": "#7cb342", "t": "🥑"})
        if what in ("all", "land"):
            for d in Doc.objects.filter(coll="listings"):
                x = d.data or {}
                if x.get("review") == "pending" or x.get("status") in ("sold", "leased"):
                    continue
                pt, ok = geo.place_of(x)
                dist = geo.km(me, pt)
                if dist is None or dist > r:
                    continue
                out["land"].append({"id": d.key, "x": x, "d": dist, "away": geo.say_km(dist), "exact": ok,
                                    "photo": (_photos(x) or [""])[0], "price": _kes(x.get("price"))})
                if ok:
                    pins.append({"lat": pt[0], "lng": pt[1], "label": f"{x.get('title', '')}"[:50], "link": f"/land/{d.key}/",
                                 "c": "#6d4c41", "t": "🏡"})
        for k in out:
            out[k].sort(key=lambda v: v["d"])
    has_profile = request.user.is_authenticated and Doc.objects.filter(coll="farmers", key=f"u{request.user.pk}").exists()
    return render(request, "market/near.html", {
        "me": me, "exact": exact, "r": r, "radii": geo.RADII, "what": what, "county": county, "out": out,
        "count": sum(len(v) for v in out.values()), "pins": json.dumps(pins), "logged": logged,
        "has_profile": has_profile, "counties": sorted(geo.COUNTY_CENTRES), "lat": g.get("lat", ""), "lng": g.get("lng", ""),
        **map_ctx(), **_help()})


# --- lorry owners: post an empty or incoming lorry, and say where the lorry is now ----------------
def _owner_trucks(request):
    if request.user.is_staff:
        return [d for d in Doc.objects.filter(coll="transporters") if (d.data or {}).get("status") == "approved"]
    keys = _my_trucks(request)
    return [d for d in Doc.objects.filter(coll="transporters", key__in=keys) if (d.data or {}).get("status") == "approved"]


@login_required(login_url="/account/login/")
def trip_new(request):
    trucks = _owner_trucks(request)
    form = {"kind": request.GET.get("kind", "empty"), "truck": trucks[0].key if len(trucks) == 1 else "", "date": "",
            "space": "", "price": "", "note": ""}
    errors = []
    if request.method == "POST":
        form = {k: (request.POST.get(k) or "").strip()[:200] for k in form}
        a, b = read_point(request.POST, "from"), read_point(request.POST, "to")
        if form["kind"] not in TRIP_KINDS:
            form["kind"] = "empty"
        if not any(t.key == form["truck"] for t in trucks):
            errors.append("Choose your lorry.")
        if not a:
            errors.append("Show where the lorry starts: press “Use my location now” or search the place.")
        if not b:
            errors.append("Show where the lorry is going: tap a market or search the place.")
        if not form["date"]:
            errors.append("Choose the day.")
        if not errors:
            Doc.objects.create(coll="trips", key=_new_id(), data={
                "kind": form["kind"], "truckId": form["truck"], "date": form["date"][:10],
                "space": geo.num(form["space"]) or 0, "price": form["price"], "note": form["note"],
                **prefixed(a, "from"), **prefixed(b, "to"), "status": "open", "owner": request.user.pk, "created": _now_ms()})
            return redirect("/lorries/mine/?posted=1")
    return render(request, "market/trip_new.html", {"trucks": trucks, "form": form, "errors": errors, "kinds": TRIP_KINDS,
                                                    **map_ctx(), **_help()}, status=400 if errors else 200)


@login_required(login_url="/account/login/")
def trip_close(request, key):
    d = Doc.objects.filter(coll="trips", key=key).first()
    if not d or request.method != "POST":
        raise Http404
    x = d.data or {}
    if not (request.user.is_staff or x.get("truckId") in _my_trucks(request)):
        raise Http404
    d.data = {**x, "status": "closed", "closed": _now_ms()}
    d.save()
    return redirect("/lorries/mine/")


@login_required(login_url="/account/login/")
def truck_here(request, key):
    """The owner taps "My lorry is here now": the lorry's spot updates for buyers nearby."""
    if request.method != "POST" or key not in _my_trucks(request) and not request.user.is_staff:
        raise Http404
    d = Doc.objects.filter(coll="transporters", key=key).first()
    pt = read_point(request.POST, "here")
    if d and pt:
        d.data = {**(d.data or {}), **pt, "seen": _now_ms()}
        d.save()
    return redirect("/lorries/mine/?here=1")


def my_trips(request):
    keys = _my_trucks(request)
    rows = []
    for d in Doc.objects.filter(coll="trips"):
        x = d.data or {}
        if x.get("truckId") in keys:
            rows.append({"id": d.key, "x": x, "kind": TRIP_KINDS.get(x.get("kind"), "")})
    rows.sort(key=lambda t: (t["x"].get("status") != "open", t["x"].get("date") or ""))
    return rows
