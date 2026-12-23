"""Demo locations: where the sample lorries park, sample empty and incoming lorry trips (mostly to and
from Nairobi and Mombasa), and a few sample farmers. All marked sample: True, with no phone numbers."""
from django.db import migrations

TRUCK_SPOTS = {
    "smptruck01": (1.0157, 35.0062, "Kitale town"), "smptruck02": (0.5143, 35.2698, "Eldoret"),
    "smptruck03": (-0.2667, 36.3833, "Ol Kalou"), "smptruck04": (-0.9706, 37.1239, "Kenol"),
    "smptruck05": (-0.7167, 36.4333, "Naivasha"), "smptruck06": (-1.4747, 36.9590, "Kitengela"),
    "smptruck07": (-1.3197, 36.8947, "Embakasi, Nairobi"), "smptruck08": (0.0463, 37.6559, "Meru town"),
    "smptruck09": (-0.0917, 34.7680, "Kisumu"), "smptruck10": (-1.4560, 36.9780, "Athi River"),
}
TRIPS = [
    ("smptrip01", "smptruck01", "empty", (-1.2869, 36.8306, "Wakulima (Marikiti) Market, Nairobi"), (1.0157, 35.0062, "Kitale"),
     8, "KES 120 per bag to Nairobi on the way back", "Dropped maize in Nairobi. Can load along Nakuru and Eldoret road."),
    ("smptrip02", "smptruck08", "incoming", (0.0463, 37.6559, "Meru town"), (-1.2869, 36.8306, "Wakulima (Marikiti) Market, Nairobi"),
     4, "Ask", "Carrying bananas, space for 4 tonnes more. Can pick up in Embu and Thika."),
    ("smptrip03", "smptruck07", "empty", (-4.0283, 39.6889, "Kongowea Market, Mombasa"), (-1.2864, 36.8172, "Nairobi"),
     6, "Cheap return load", "Refrigerated truck going back empty from Mombasa. Good for fruit, fish, milk."),
    ("smptrip04", "smptruck05", "incoming", (-0.7167, 36.4333, "Naivasha"), (-4.0283, 39.6889, "Kongowea Market, Mombasa"),
     3, "KES 9 per head of cabbage", "Cabbages to Mombasa. Space for 3 tonnes, can stop at Mlolongo."),
]
FARMERS = [
    ("smpfarm01", "Sample: Wekesa farm", "Maize, beans", (1.0310, 35.0180), "Kiminini", "Trans Nzoia"),
    ("smpfarm02", "Sample: Njeri shamba", "Potatoes, cabbages", (-0.2550, 36.3990), "Ol Kalou", "Nyandarua"),
    ("smpfarm03", "Sample: Mutua farm", "Mangoes, pawpaw", (-1.5320, 37.2700), "Machakos", "Machakos"),
    ("smpfarm04", "Sample: Achieng farm", "Fish ponds, sukuma", (-0.1050, 34.7800), "Kisumu", "Kisumu"),
]


def add(apps, schema_editor):
    Doc = apps.get_model("store", "Doc")
    for key, (la, ln, spot) in TRUCK_SPOTS.items():
        d = Doc.objects.filter(coll="transporters", key=key).first()
        if d and not (d.data or {}).get("lat"):
            d.data = {**d.data, "lat": la, "lng": ln, "spot": spot, "how": "sample"}
            d.save()
    for i, (key, truck, kind, a, b, space, price, note) in enumerate(TRIPS):
        Doc.objects.update_or_create(coll="trips", key=key, defaults={"data": {
            "kind": kind, "truckId": truck, "date": "2027-01-15", "space": space, "price": price, "note": note,
            "fromLat": a[0], "fromLng": a[1], "fromSpot": a[2], "toLat": b[0], "toLng": b[1], "toSpot": b[2],
            "status": "open", "sample": True, "created": 1765000000000 - i * 1000}})
    for i, (key, name, crops, pt, spot, county) in enumerate(FARMERS):
        Doc.objects.update_or_create(coll="farmers", key=key, defaults={"data": {
            "name": name, "crops": crops, "lat": pt[0], "lng": pt[1], "spot": spot, "county": county, "phone": "",
            "about": "Sample farmer to show how the map works.", "show": True, "sample": True,
            "created": 1765000000000 - i * 1000}})


def remove(apps, schema_editor):
    Doc = apps.get_model("store", "Doc")
    Doc.objects.filter(key__startswith="smptrip").delete()
    Doc.objects.filter(key__startswith="smpfarm").delete()


class Migration(migrations.Migration):
    dependencies = [("market", "0002_sample_loads")]
    operations = [migrations.RunPython(add, remove)]
