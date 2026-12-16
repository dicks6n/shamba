"""Building materials: quarry products (ballast, hardcore, machine-cut stones, sand, quarry dust, murram)
and other materials (blocks, cement, steel, timber, roofing). /materials/

Suppliers post from their account and the team approves. Buyers order for delivery or pickup;
the team confirms the price, transport and date with them.
"""
import json
import secrets
import string
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.safestring import mark_safe

from store.models import Doc

# key, name, usual unit, quarry product?, colours for the drawing (pile, shade)
CATEGORIES = [
    ("ballast", "Ballast", "tonne", True, ("#8a8f94", "#5f656b")),
    ("hardcore", "Hardcore", "lorry (18 t)", True, ("#9b8f7d", "#6d6252")),
    ("stones", "Machine-cut stones", "piece", True, ("#d9c9a3", "#b39e72")),
    ("sand", "Sand", "tonne", True, ("#d8b46a", "#b48a3f")),
    ("dust", "Quarry dust", "tonne", True, ("#b9b4ab", "#8f8a80")),
    ("murram", "Murram", "lorry (18 t)", True, ("#b4572e", "#8a3f1f")),
    ("blocks", "Blocks and bricks", "piece", False, ("#c4c7c9", "#9a9ea1")),
    ("cement", "Cement", "bag (50 kg)", False, ("#7d858c", "#565d63")),
    ("steel", "Steel and rebar", "piece (12 m)", False, ("#6f7a83", "#46505a")),
    ("timber", "Timber", "piece", False, ("#b98a55", "#8a6236")),
    ("roofing", "Roofing", "sheet", False, ("#b8461f", "#8a3214")),
    ("other", "Other materials", "unit", False, ("#9aa59c", "#6d7a70")),
]
CAT = {c[0]: c for c in CATEGORIES}
DELIVERY = [("both", "Delivery or pickup"), ("delivery", "Delivery only"), ("pickup", "Pickup at the yard or quarry")]
ORDER_STATUS = [("pending", "New"), ("confirmed", "Confirmed"), ("road", "On the road"), ("delivered", "Delivered"),
                ("cancelled", "Cancelled")]


def art(cat):
    """A simple drawing of the material, used when a listing has no photo yet."""
    key, name, unit, quarry, (pile, shade) = CAT.get(cat, CAT["other"])
    if key == "stones" or key == "blocks":
        bricks = "".join(f'<rect x="{60 + c * 46 + (r % 2) * 23}" y="{150 - r * 26}" width="44" height="24" rx="2" fill="{pile}" stroke="{shade}" stroke-width="2"/>'
                         for r in range(4) for c in range(4 - (r % 2)))
        body = bricks
    elif key == "cement":
        body = "".join(f'<rect x="{70 + i * 58}" y="{120 - (i % 2) * 6}" width="52" height="56" rx="8" fill="{pile}" stroke="{shade}" stroke-width="2"/>'
                       f'<text x="{96 + i * 58}" y="{152 - (i % 2) * 6}" text-anchor="middle" font-family="Archivo,sans-serif" font-weight="800" font-size="11" fill="#fff">50 KG</text>'
                       for i in range(3))
    elif key in ("steel", "timber"):
        body = "".join(f'<rect x="50" y="{100 + i * 14}" width="220" height="10" rx="5" fill="{pile if i % 2 else shade}"/>'
                       for i in range(6))
    elif key == "roofing":
        body = "".join(f'<path d="M50 {150 - i * 12} Q70 {138 - i * 12} 90 {150 - i * 12} T130 {150 - i * 12} T170 {150 - i * 12} T210 {150 - i * 12} T250 {150 - i * 12} V{160 - i * 12} H50Z" fill="{pile if i % 2 else shade}"/>'
                       for i in range(4))
    else:
        dots = "".join(f'<circle cx="{90 + (i * 37) % 140}" cy="{150 - (i * 23) % 50}" r="{3 + i % 3}" fill="{shade}"/>'
                       for i in range(18)) if key in ("ballast", "hardcore", "dust") else ""
        body = (f'<path d="M30 176 C70 96 120 70 160 70 C200 70 250 96 290 176Z" fill="{pile}"/>'
                f'<path d="M160 70 C200 70 250 96 290 176 H200 C190 130 175 95 160 70Z" fill="{shade}" opacity=".5"/>{dots}')
    return mark_safe(
        f'<svg viewBox="0 0 320 200" preserveAspectRatio="xMidYMid slice" role="img" aria-label="{name}">'
        f'<rect width="320" height="200" fill="#e9e4d8"/><rect y="176" width="320" height="24" fill="#cbbf9f"/>{body}'
        f'<text x="160" y="38" text-anchor="middle" font-family="Archivo,sans-serif" font-weight="800" font-size="17" fill="#0f3a2a">{name.upper()}</text></svg>')


def _num(v):
    try:
        return int(float(v)) if str(v).strip() != "" else None
    except (TypeError, ValueError):
        return None


def _counties():
    try:
        loc = json.loads((Path(settings.BASE_DIR) / "locations.json").read_text(encoding="utf-8"))
        return sorted(c[0] for c in loc["c"])
    except (OSError, ValueError, KeyError):
        return []


def _item(d):
    x = d.data or {}
    c = CAT.get(x.get("cat"), CAT["other"])
    photos = [p.get("id") if isinstance(p, dict) else p for p in (x.get("photos") or [])]
    return {"id": d.key, "x": x, "cat": c[1], "quarry": c[3], "photo": f"/_blob/{photos[0]}" if photos else "",
            "photos": photos, "art": art(x.get("cat")), "where": ", ".join(p for p in (x.get("area"), x.get("county")) if p),
            "delivery": dict(DELIVERY).get(x.get("delivery"), "")}


def _live():
    return [d for d in Doc.objects.filter(coll="materials")
            if (d.data or {}).get("review") != "pending" and (d.data or {}).get("status") != "hidden"]


def browse(request):
    cat, county, q = request.GET.get("cat", ""), request.GET.get("county", ""), request.GET.get("q", "").strip()
    items = []
    for d in _live():
        x = d.data or {}
        if cat == "quarry" and not CAT.get(x.get("cat"), CAT["other"])[3]:
            continue
        if cat and cat != "quarry" and x.get("cat") != cat:
            continue
        if county and x.get("county") != county:
            continue
        if q and q.lower() not in json.dumps(x, ensure_ascii=False).lower():
            continue
        items.append(_item(d))
    items.sort(key=lambda i: (i["x"].get("status") == "soldout", -(i["x"].get("created") or 0)))
    counts = {}
    for d in _live():
        k = (d.data or {}).get("cat")
        counts[k] = counts.get(k, 0) + 1
    cats = [{"key": c[0], "name": c[1], "n": counts.get(c[0], 0), "quarry": c[3]} for c in CATEGORIES]
    return render(request, "materials/browse.html", {
        "items": items, "cats": cats, "cat": cat, "county": county, "q": q, "counties": _counties(),
        "cat_name": "Quarry products" if cat == "quarry" else CAT[cat][1] if cat in CAT else "",
        "total": sum(counts.values())})


def detail(request, key):
    d = Doc.objects.filter(coll="materials", key=key).first()
    staff = request.user.is_authenticated and request.user.is_staff
    if not d or ((d.data or {}).get("review") == "pending" and not staff
                 and (d.data or {}).get("owner") != getattr(request.user, "pk", None)):
        raise Http404
    item = _item(d)
    x = item["x"]
    form = {"qty": x.get("min") or 1, "mode": "delivery" if x.get("delivery") != "pickup" else "pickup",
            "county": x.get("county", ""), "address": "", "date": "", "note": ""}
    errors = []
    sacco_cards = []
    if request.user.is_authenticated:
        from sacco.models import Card
        sacco_cards = list(Card.objects.filter(member__user=request.user, status="active", member__status="active"))
    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect(f"/account/login/?next=/materials/{key}/")
        form = {k: request.POST.get(k, "").strip()[:300] for k in form}
        qty = _num(form["qty"])
        if not qty or qty < 1:
            errors.append("Enter how many you need.")
        elif x.get("min") and qty < int(x["min"]):
            errors.append(f"The smallest order is {x['min']} {x.get('unit', '')}.")
        if form["mode"] == "delivery" and not form["address"]:
            errors.append("Tell us where to deliver.")
        if x.get("status") == "soldout":
            errors.append("This is sold out right now.")
        pay_by = request.POST.get("pay", "later")
        card = next((c for c in sacco_cards if str(c.pk) == request.POST.get("card")), None) if pay_by == "card" else None
        if pay_by == "card" and not card:
            errors.append("Choose your Shamba Pay card.")
        if not errors:
            from django.db import transaction
            from members.models import Profile
            from sacco.services import BankError, card_pay
            p = Profile.objects.filter(user=request.user).first()
            phone = ("0" + p.phone[3:]) if p else request.user.username
            price = _num(x.get("price")) or 0
            okey = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(20))
            extra = {}
            try:
                with transaction.atomic():
                    if card:
                        e = card_pay(card, price * qty, request.POST.get("pin", ""), f"{qty} {x.get('unit', '')} {x.get('title', '')}", okey)
                        extra = {"paidBy": "card", "paid": True, "cardMember": card.member_id, "cardEntry": e.pk,
                                 "cardLast4": card.last4}
                    Doc.objects.create(coll="orders", key=okey, data={**extra,
                    "kind": "material", "materialId": key, "title": x.get("title", ""), "cat": x.get("cat", ""),
                    "qty": qty, "unit": x.get("unit", ""), "price": price, "total": price * qty, "mode": form["mode"],
                    "county": form["county"], "addr": form["address"], "date": form["date"], "note": form["note"],
                    "supplier": x.get("name", ""), "supplierPhone": x.get("phone", ""), "supplierOwner": x.get("owner"),
                    "name": request.user.get_full_name() or phone, "phone": phone, "owner": request.user.pk,
                    "status": "pending", "created": int(timezone.now().timestamp() * 1000)})
            except BankError as ex:
                errors.append(str(ex))
            if not errors:
                messages.success(request, ("Paid with your card ending " + card.last4 + ". " if card else "")
                                 + "Order sent. Our team will call you to confirm transport and the date.")
                return redirect("/account/")
    more = [_item(o) for o in _live() if o.key != key and (o.data or {}).get("cat") == x.get("cat")][:3]
    return render(request, "materials/detail.html", {"item": item, "form": form, "errors": errors, "more": more,
                                                      "counties": _counties(), "delivery": DELIVERY,
                                                      "sacco_cards": sacco_cards})
