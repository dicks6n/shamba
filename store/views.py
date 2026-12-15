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
TEAM_ONLY = {"orders", "transporters"}
REVIEWED = {"listings", "produce", "materials"}         # pending posts stay hidden from the public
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
