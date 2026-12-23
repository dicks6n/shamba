"""A small JSON store that stands in for the claude.ai runtime the land page was written for.

Everyone can read the public collections. Only staff (the team, signed in at /team/) can write,
read orders and transporters, or see posts still waiting for approval.
"""
import json
import re
import secrets
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET

from .models import Asset, Doc

PUBLIC = {"listings", "produce", "pools", "site", "materials"}
TEAM_ONLY = {"orders", "transporters", "farmers", "trips"}
REVIEWED = {"listings", "produce", "materials", "pools"}         # pending posts stay hidden from the public
NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_DOC = 200_000                           # bytes of JSON per document
MAX_UPLOAD = 10 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def _err(msg, status):
    return JsonResponse({"error": msg}, status=status)


def _staff(request):
    return request.user.is_authenticated and request.user.is_staff


def _visible(request, coll, data):
    return _staff(request) or coll not in REVIEWED or (data or {}).get("review") != "pending"


def _check(request, coll, key=None):
    if coll not in PUBLIC | TEAM_ONLY or (key is not None and not NAME.match(key)):
        return _err("Unknown collection", 404)
    if coll in TEAM_ONLY and not _staff(request):
        return _err("Only the team can see this", 403)
    return None


def me(request):
    u = request.user
    return JsonResponse({"staff": _staff(request), "member": u.is_authenticated and not _staff(request),
                         "name": (u.get_short_name() or u.get_username()) if u.is_authenticated else ""})


def collection(request, coll):
    bad = _check(request, coll)
    if bad:
        return bad
    if request.method != "GET":
        return _err("Method not allowed", 405)
    docs = [{"id": d.key, "data": d.data} for d in Doc.objects.filter(coll=coll)
            if _visible(request, coll, d.data)]
    return JsonResponse({"docs": docs})


def document(request, coll, key):
    bad = _check(request, coll, key)
    if bad:
        return bad
    if request.method == "GET":
        d = Doc.objects.filter(coll=coll, key=key).first()
        if not d or not _visible(request, coll, d.data):
            return JsonResponse({"exists": False, "data": None})
        return JsonResponse({"exists": True, "data": d.data})
    if not _staff(request):
        return _err("Only the team can change this", 403)
    if request.method == "DELETE":
        Doc.objects.filter(coll=coll, key=key).delete()
        return JsonResponse({"ok": True})
    if request.method not in ("PUT", "PATCH"):
        return _err("Method not allowed", 405)
    if len(request.body) > MAX_DOC:
        return _err("Too large", 413)
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return _err("Bad JSON", 400)
    if not isinstance(body, dict):
        return _err("Bad JSON", 400)
    d, _ = Doc.objects.get_or_create(coll=coll, key=key)
    if request.method == "PATCH":
        d.data = {**(d.data or {}), **body}
    else:
        d.data = body
    d.save()
    return JsonResponse({"ok": True})


def upload(request):
    if request.method != "POST":
        return _err("Method not allowed", 405)
    if not _staff(request):
        return _err("Only the team can upload photos", 403)
    f = request.FILES.get("file")
    if not f:
        return _err("No file", 400)
    if f.size > MAX_UPLOAD:
        return _err("Photos must be under 10 MB", 413)
    ctype = (f.content_type or "").split(";")[0].lower()
    if ctype not in IMAGE_TYPES:
        return _err("Only JPEG, PNG, WebP or GIF photos", 415)
    key = secrets.token_hex(16)
    f.name = key + IMAGE_TYPES[ctype]
    Asset.objects.create(key=key, file=f, content_type=ctype)
    return JsonResponse({"id": key, "url": "/_blob/" + key})


@require_GET
def blob(request, key):
    a = Asset.objects.filter(key=key).first()
    if not a or not a.file:
        raise Http404
    try:
        resp = FileResponse(a.file.open("rb"), content_type=a.content_type)
    except FileNotFoundError:
        raise Http404
    resp["Cache-Control"] = "public, max-age=31536000, immutable"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


@ensure_csrf_cookie
@require_GET
def page(request):
    """The land page, with the bridge script that connects it to this server."""
    html = (Path(settings.BASE_DIR) / "index.html").read_text(encoding="utf-8")
    bridge = (Path(__file__).resolve().parent / "static" / "store" / "bridge.js").read_text(encoding="utf-8")
    # Inline, so the page works even if the Web tab's static files mapping is missing.
    html = html.replace("<head>", "<head>\n<script>\n" + bridge.replace("</", "<\\/") + "\n</script>", 1)
    return HttpResponse(html)


@require_GET
def locations(request):
    return FileResponse(open(Path(settings.BASE_DIR) / "locations.json", "rb"), content_type="application/json")


def team(request):
    """Team sign-in. Once signed in, the control panel opens and the land page shows the team tools too."""
    return redirect("/control/")


# --- Home page: one simple page for everything ------------------------------------------------
def _first_photo(x):
    ph = (x or {}).get("photos") or []
    first = ph[0] if ph else None
    if isinstance(first, dict):
        first = first.get("id")
    return f"/_blob/{first}" if first else ""


def _kes(v):
    try:
        return f"{int(float(v)):,}"
    except (TypeError, ValueError):
        return ""


PRODUCE_COLOURS = {"avocado": ("#3f6b2a", "#9cc26a"), "onion": ("#8e3b5e", "#d9a3bd"), "potato": ("#a57a45", "#e3c59a"),
                   "tomato": ("#c0392b", "#f5a097"), "maize": ("#d9a404", "#f6dd8a"), "bean": ("#6d3b1f", "#c9a17f"),
                   "cabbage": ("#4f8a3a", "#bfe0a5"), "banana": ("#c9a400", "#f7e58a")}


def produce_art(crop):
    """A simple picture for produce posted without a photo."""
    from django.utils.html import escape
    from django.utils.safestring import mark_safe
    name = (crop or "Produce").strip()
    dark, light = next((v for k, v in PRODUCE_COLOURS.items() if k in name.lower()), ("#0f3a2a", "#9fc9a8"))
    dots = "".join(f'<circle cx="{60 + (i * 53) % 200}" cy="{120 - (i * 29) % 70}" r="{26 + i % 3 * 4}" fill="{dark if i % 2 else light}"/>'
                   for i in range(9))
    return mark_safe(f'<svg viewBox="0 0 320 240" preserveAspectRatio="xMidYMid slice" role="img" aria-label="{escape(name)}">'
                     f'<rect width="320" height="240" fill="#f1ede3"/>{dots}<rect y="170" width="320" height="70" fill="{dark}"/>'
                     f'<text x="160" y="217" text-anchor="middle" font-family="Archivo,sans-serif" font-weight="900" '
                     f'font-size="34" fill="#fff">{escape(name.upper())}</text></svg>')


def home(request):
    """The front page: say what we do, let people search land at once, and show the best of each part."""
    import json as _json
    from django.shortcuts import render
    from materials.views import _item as material_item, _live as live_materials
    land, produce, materials = [], [], []
    for d in Doc.objects.filter(coll="listings"):
        x = d.data or {}
        if x.get("review") == "pending" or x.get("status") in ("sold", "leased"):
            continue
        size = x.get("size")
        land.append({"title": x.get("title", ""), "photo": _first_photo(x), "price": _kes(x.get("price")),
                     "per": x.get("basis", "") if "per" in str(x.get("basis", "")) else "",
                     "size": f"{size} {x.get('unit', 'acres')}" if size else "",
                     "kind": "For lease" if x.get("kind") == "lease" else "For sale",
                     "deed": x.get("deed", ""), "where": ", ".join(p for p in (x.get("area"), x.get("county")) if p),
                     "verified": x.get("review") == "verified" or len(x.get("checks") or {}) >= 4,
                     "featured": bool(x.get("featured")), "link": f"/land/{d.key}/", "created": x.get("created") or 0})
    for d in Doc.objects.filter(coll="produce"):
        x = d.data or {}
        if x.get("review") == "pending" or x.get("status") == "soldout":
            continue
        produce.append({"title": " ".join(p for p in (x.get("crop"), x.get("variety")) if p), "photo": _first_photo(x),
                        "art": produce_art(x.get("crop")), "price": _kes(x.get("price")), "unit": x.get("unit", ""),
                        "where": ", ".join(p for p in (x.get("area"), x.get("county")) if p),
                        "link": f"/produce/{d.key}/", "created": x.get("created") or 0})
    for d in live_materials():
        i = material_item(d)
        x = i["x"]
        materials.append({"title": x.get("title", ""), "cat": i["cat"], "photo": i["photo"], "art": i["art"],
                          "price": _kes(x.get("price")), "unit": x.get("unit", ""), "where": i["where"],
                          "link": f"/materials/{d.key}/", "created": x.get("created") or 0})
    land.sort(key=lambda f: (not f["verified"], not f["featured"], not f["photo"], -f["created"]))
    produce.sort(key=lambda f: (not f["photo"], -f["created"]))
    materials.sort(key=lambda f: -f["created"])
    hero = next((f for f in land if f["featured"] and f["photo"]), None) or next((f for f in land if f["photo"]), None)
    try:
        loc = _json.loads((Path(settings.BASE_DIR) / "locations.json").read_text(encoding="utf-8"))
        counties = sorted(c[0] for c in loc["c"])
    except (OSError, ValueError, KeyError):
        counties = []
    pic = lambda rows, n=0: ([r["photo"] for r in rows if r["photo"]] + [""] * 3)[n]
    return render(request, "store/home.html", {
        "hero": hero, "land": land[:6], "produce": produce[:4], "materials": materials[:4], "counties": counties,
        "counts": {"land": len(land), "verified": sum(1 for f in land if f["verified"]), "produce": len(produce),
                   "materials": len(materials),
                   "lorries": sum(1 for d in Doc.objects.filter(coll="pools")
                                  if (d.data or {}).get("status") in ("open", "loading", "road")
                                  and (d.data or {}).get("review") != "pending"),
                   "trucks": sum(1 for d in Doc.objects.filter(coll="transporters") if (d.data or {}).get("status") == "approved")},
        "pic_land": pic(land, 1) or pic(land), "pic_lease": pic(land, 2) or pic(land), "pic_produce": pic(produce),
        "pic_lorry": pic(produce, 1) or pic(produce)})
