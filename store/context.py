from .models import Doc


def brand(request):
    """Business name and logo for every page that uses the site look."""
    d = Doc.objects.filter(coll="site", key="info").first()
    info = (d.data if d else None) or {}
    path = request.path
    tab = ("home" if path == "/" else "sacco" if path.startswith("/sacco/") else "materials" if path.startswith("/materials/")
           else "land" if path.startswith("/land/") else "produce" if path.startswith("/produce/")
           else "lorries" if path.startswith(("/lorries/", "/transport/")) else "near" if path.startswith("/near/")
           else "sell" if path.startswith("/account/sell/") else "me" if path.startswith("/account/") else "")
    return {"tab": tab, "site_name": info.get("name") or "Shamba Yetu Lands",
            "logo": f"/_blob/{info['logo']}" if info.get("logo") else "", "site_info": info}
