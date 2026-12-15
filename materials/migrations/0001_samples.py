"""Sample building-materials listings so the page isn't empty. Marked sample: True; the team
edits or deletes them in /control/materials/. Prices are typical Kenyan prices in late 2026."""
from django.db import migrations

SAMPLES = [
    ("ballast", "3/4 inch ballast, machine crushed", "3/4 inch (20 mm)", 2300, "tonne", 7, "Machakos", "Mavoko", "Mlolongo quarries",
     "both", "Tipper delivers 7 to 20 tonnes around Nairobi and Machakos. Transport quoted by distance.",
     "Clean, well-graded ballast for slabs, columns and beams."),
    ("stones", "Machine-cut stones 9x9", "9 x 9 inch, 6 x 9 also available", 58, "piece", 500, "Machakos", "Mavoko", "Kitengela road",
     "both", "Lorry of 1,200 to 1,500 stones.", "Smooth machine-cut stones for walls and foundations."),
    ("sand", "River sand, washed", "Coarse building sand", 2100, "tonne", 7, "Machakos", "Machakos Town", "Masii",
     "delivery", "Delivered by tipper only.", "Sharp river sand for plaster and concrete. Sieved on request."),
    ("dust", "Quarry dust", "Fine", 1500, "tonne", 7, "Kiambu", "Juja", "Juja quarries",
     "both", "", "For blocks, paving, and as a cheaper sand substitute for some work."),
    ("hardcore", "Hardcore for foundations", "Mixed size", 16000, "lorry (18 t)", 1, "Kiambu", "Juja", "Juja quarries",
     "delivery", "Price includes delivery within 20 km.", "Hardcore for foundation fill and access roads."),
    ("murram", "Red murram", "Road murram", 14000, "lorry (18 t)", 1, "Kajiado", "Kajiado East", "Kitengela",
     "delivery", "Price includes delivery within 15 km.", "For driveways, farm roads and levelling plots."),
    ("blocks", "Concrete blocks 6 inch", "6 x 9 x 18 inch", 65, "piece", 200, "Nakuru", "Nakuru Town East", "Lanet",
     "both", "", "Vibrated concrete blocks, cured for 14 days."),
    ("cement", "Cement 42.5N", "50 kg bag", 780, "bag (50 kg)", 10, "Nairobi", "Embakasi East", "Mombasa Road",
     "both", "Free delivery for 100 bags or more within Nairobi.", "Fresh stock. Ask for the price on full trucks."),
    ("steel", "Y12 deformed bars", "12 mm, 12 m", 1150, "piece (12 m)", 10, "Nairobi", "Embakasi East", "Mombasa Road",
     "both", "", "High-yield rebar. Y8, Y10 and Y16 also in stock."),
    ("roofing", "Mabati, box profile gauge 30", "Gauge 30, 3 m", 1350, "sheet", 10, "Kisumu", "Kisumu Central", "Kisumu town",
     "both", "", "Pre-painted box profile sheets in brown, green and blue."),
]


def add(apps, schema_editor):
    Doc = apps.get_model("store", "Doc")
    if Doc.objects.filter(coll="materials").exists():
        return
    for i, (cat, title, grade, price, unit, mn, county, cons, area, delivery, dnote, desc) in enumerate(SAMPLES):
        Doc.objects.create(coll="materials", key=f"smpmat{i + 1:02d}", data={
            "cat": cat, "title": title, "grade": grade, "price": price, "unit": unit, "min": mn, "county": county,
            "constituency": cons, "area": area, "delivery": delivery, "deliveryNote": dnote, "desc": desc,
            "status": "available", "review": "approved", "photos": [], "ref": f"MSMP-{i + 1:02d}",
            "name": "Sample supplier", "phone": "", "sample": True, "created": 1765000000000 - i * 1000})


def remove(apps, schema_editor):
    apps.get_model("store", "Doc").objects.filter(coll="materials", key__startswith="smpmat").delete()


class Migration(migrations.Migration):
    dependencies = [("store", "0002_clear_old_payee_name")]
    operations = [migrations.RunPython(add, remove)]
