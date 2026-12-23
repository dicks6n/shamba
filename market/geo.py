"""Places and distances.

Exact spots come from the phone's GPS (often within 5 to 20 m outdoors) and a pin the person can drag
on a satellite map. The county centres below are only a fallback for people who cannot share GPS.
"""
import math

# County headquarters, approximate (latitude, longitude).
COUNTY_CENTRES = {
    "Mombasa": (-4.0435, 39.6682), "Kwale": (-4.1816, 39.4606), "Kilifi": (-3.6305, 39.8499),
    "Tana River": (-1.4824, 40.0317), "Lamu": (-2.2717, 40.9020), "Taita-Taveta": (-3.3960, 38.5560),
    "Garissa": (-0.4532, 39.6461), "Wajir": (1.7471, 40.0573), "Mandera": (3.9366, 41.8670),
    "Marsabit": (2.3346, 37.9899), "Isiolo": (0.3546, 37.5822), "Meru": (0.0463, 37.6559),
    "Tharaka-Nithi": (-0.3333, 37.6500), "Embu": (-0.5389, 37.4596), "Kitui": (-1.3667, 38.0106),
    "Machakos": (-1.5177, 37.2634), "Makueni": (-1.7833, 37.6333), "Nyandarua": (-0.2667, 36.3833),
    "Nyeri": (-0.4201, 36.9476), "Kirinyaga": (-0.4989, 37.2803), "Murang'a": (-0.7210, 37.1526),
    "Kiambu": (-1.1714, 36.8356), "Turkana": (3.1191, 35.5973), "West Pokot": (1.2389, 35.1119),
    "Samburu": (1.0968, 36.6980), "Trans Nzoia": (1.0157, 35.0062), "Uasin Gishu": (0.5143, 35.2698),
    "Elgeyo-Marakwet": (0.6703, 35.5081), "Nandi": (0.2039, 35.1050), "Baringo": (0.4919, 35.7430),
    "Laikipia": (0.0167, 37.0667), "Nakuru": (-0.3031, 36.0800), "Narok": (-1.0783, 35.8601),
    "Kajiado": (-1.8524, 36.7768), "Kericho": (-0.3689, 35.2863), "Bomet": (-0.7813, 35.3416),
    "Kakamega": (0.2827, 34.7519), "Vihiga": (0.0833, 34.7167), "Bungoma": (0.5635, 34.5606),
    "Busia": (0.4608, 34.1115), "Siaya": (0.0607, 34.2881), "Kisumu": (-0.0917, 34.7680),
    "Homa Bay": (-0.5273, 34.4571), "Migori": (-1.0634, 34.4731), "Kisii": (-0.6817, 34.7667),
    "Nyamira": (-0.5669, 34.9341), "Nairobi": (-1.2864, 36.8172),
}

# Where most food goes: Nairobi and Mombasa first, then the big upcountry markets. Approximate.
MARKETS = [
    ("Wakulima (Marikiti) Market, Nairobi", -1.2869, 36.8306, "Nairobi"),
    ("Githurai 45 Market, Nairobi", -1.2005, 36.9156, "Nairobi"),
    ("Kangemi Market, Nairobi", -1.2646, 36.7469, "Nairobi"),
    ("Muthurwa Market, Nairobi", -1.2883, 36.8325, "Nairobi"),
    ("City Park / Westlands, Nairobi", -1.2635, 36.8090, "Nairobi"),
    ("Kongowea Market, Mombasa", -4.0283, 39.6889, "Mombasa"),
    ("Mombasa Island (Marikiti), Mombasa", -4.0610, 39.6700, "Mombasa"),
    ("Kibuye Market, Kisumu", -0.0886, 34.7728, "Kisumu"),
    ("Nakuru Wakulima Market", -0.2833, 36.0667, "Nakuru"),
    ("Eldoret Municipal Market", 0.5167, 35.2833, "Uasin Gishu"),
    ("Thika town market", -1.0333, 37.0693, "Kiambu"),
    ("Karatina Market", -0.4833, 37.1333, "Nyeri"),
    ("Kitengela town", -1.4747, 36.9590, "Kajiado"),
    ("Machakos town market", -1.5177, 37.2634, "Machakos"),
]
CITIES = ("Nairobi", "Mombasa")
RADII = [5, 10, 25, 50, 100, 200]


def num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def point(lat, lng):
    """A valid point in or near Kenya, or None."""
    la, ln = num(lat), num(lng)
    if la is None or ln is None or not (-5.5 <= la <= 5.5 and 33.5 <= ln <= 42.5):
        return None
    return (round(la, 6), round(ln, 6))


def of(x, prefix=""):
    """The point stored on a record (lat/lng, or fromLat/fromLng with prefix 'from')."""
    if prefix:
        return point(x.get(prefix + "Lat"), x.get(prefix + "Lng"))
    return point(x.get("lat"), x.get("lng"))


def place_of(x, prefix="", county_key="county"):
    """Exact point if known, else the county centre. Returns (point, exact)."""
    p = of(x, prefix)
    if p:
        return p, True
    c = COUNTY_CENTRES.get(x.get(county_key) or "")
    return (c, False) if c else (None, False)


def km(a, b):
    if not a or not b:
        return None
    r = 6371.0
    la1, ln1, la2, ln2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((ln2 - ln1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def say_km(d):
    if d is None:
        return ""
    if d < 1:
        return f"{int(round(d * 1000 / 50) * 50) or 50} m away"
    return f"{d:.1f} km away" if d < 10 else f"{round(d):,} km away"


def blur(p, metres=500):
    """Round a home or farm to a grid of about `metres`, so the exact spot is never shown publicly."""
    if not p:
        return None
    step = metres / 111_000
    return (round(round(p[0] / step) * step, 5), round(round(p[1] / step) * step, 5))


def directions(p):
    return f"https://www.google.com/maps/dir/?api=1&destination={p[0]},{p[1]}" if p else ""


def maps_link(p):
    return f"https://www.google.com/maps/search/?api=1&query={p[0]},{p[1]}" if p else ""
