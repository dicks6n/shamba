"""Put the sample lorries to work: link the sample shared lorries to sample trucks, and add two
sample loads further along (loading, on the road) so every stage can be seen."""
from django.db import migrations

LINKS = {"sample-lorry-maize": "smptruck01", "sample-lorry-potatoes": "smptruck03", "sample-lorry-tomatoes": "smptruck06"}
NEW = [
    ("smpload01", "smptruck04", {"crop": "Avocados", "variety": "Hass", "produceId": "sample-avocados", "unit": "kg",
                                 "capacity": 4000, "reserved": 3600, "price1": 75, "price2": 72, "price3": 69, "t2": 100, "t3": 500,
                                 "fromCounty": "Murang'a", "fromArea": "Ithiru", "fromWard": "Ithiru", "leaves": "2026-12-23",
                                 "drops": [{"name": "Wakulima Market", "where": "Nairobi CBD", "time": "6am to 9am"},
                                           {"name": "Thika town", "where": "Main bus park", "time": "10am to 12pm"}],
                                 "status": "loading", "charge": 15, "farmPrice": 60}),
    ("smpload02", "smptruck05", {"crop": "Cabbages", "variety": "Gloria F1", "unit": "head", "capacity": 3000, "reserved": 3000,
                                 "price1": 45, "price2": 42, "price3": 40, "t2": 100, "t3": 500, "fromCounty": "Nakuru",
                                 "fromArea": "Kinangop road", "fromWard": "Naivasha East", "leaves": "2026-12-21",
                                 "drops": [{"name": "Kitengela", "where": "Town bus park", "time": "1pm to 4pm"},
                                           {"name": "Kajiado town", "where": "Market", "time": "4pm to 6pm"}],
                                 "status": "road", "charge": 8, "farmPrice": 37}),
]


def add(apps, schema_editor):
    Doc = apps.get_model("store", "Doc")
    trucks = {d.key: d.data for d in Doc.objects.filter(coll="transporters", key__startswith="smptruck")}

    def truck_fields(tid):
        t = trucks.get(tid) or {}
        return {"truckId": tid, "truck": " ".join(p for p in (t.get("type"), t.get("plate")) if p),
                "truckName": t.get("name", ""), "truckPhone": ""}

    for key, tid in LINKS.items():
        d = Doc.objects.filter(coll="pools", key=key).first()
        if d and not (d.data or {}).get("truckId"):
            d.data = {**d.data, **truck_fields(tid)}
            d.save()
    for i, (key, tid, data) in enumerate(NEW):
        Doc.objects.update_or_create(coll="pools", key=key, defaults={"data": {
            **data, **truck_fields(tid), "coordName": "Lorry desk", "coordPhone": "", "photos": [], "credits": [],
            "ref": f"T-SMPL{i + 1}", "review": "approved", "sample": True, "created": 1765000000000 - i * 1000}})


def remove(apps, schema_editor):
    apps.get_model("store", "Doc").objects.filter(coll="pools", key__startswith="smpload").delete()


class Migration(migrations.Migration):
    dependencies = [("market", "0001_sample_lorries")]
    operations = [migrations.RunPython(add, remove)]
