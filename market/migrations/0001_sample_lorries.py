"""Sample lorries with Kenyan number plates so buyers can try "Start a lorry". Marked sample: True and
already approved (papers checked); the team edits or deletes them in /control/transporters/."""
from django.db import migrations

# plate, vehicle, tonnes, county, town, routes, days, insured
SAMPLES = [
    ("KDA 412B", "Lorry (7 to 10 tonnes)", 10, "Trans Nzoia", "Kitale", "Kitale to Eldoret, Nakuru and Nairobi", "Monday to Saturday", True),
    ("KCZ 908M", "Truck (14 tonnes and more)", 20, "Uasin Gishu", "Eldoret", "Eldoret to Nairobi, Mombasa", "Every day", True),
    ("KDG 175T", "Canter (3 to 5 tonnes)", 5, "Nyandarua", "Ol Kalou", "Ol Kalou, Njabini to Nairobi markets", "Monday to Friday", True),
    ("KCB 233L", "Canter (3 to 5 tonnes)", 4, "Murang'a", "Kenol", "Murang'a and Kirinyaga to Nairobi, Thika", "Every day", True),
    ("KBZ 560P", "Lorry (7 to 10 tonnes)", 8, "Nakuru", "Naivasha", "Naivasha, Mai Mahiu to Nairobi, Kajiado", "Tuesday to Sunday", True),
    ("KDK 081F", "Pickup (up to 1 tonne)", 1, "Kajiado", "Kitengela", "Kitengela, Isinya, Athi River, Rongai", "Every day", False),
    ("KCS 347H", "Refrigerated truck", 6, "Nairobi", "Embakasi", "Nairobi to Mombasa, Kisumu (fresh produce)", "Monday to Saturday", True),
    ("KDE 769Q", "Lorry (7 to 10 tonnes)", 10, "Meru", "Meru town", "Meru, Embu to Nairobi and Machakos", "Monday to Saturday", True),
    ("KCH 120W", "Canter (3 to 5 tonnes)", 3, "Kisumu", "Kisumu", "Kisumu, Kericho, Kisii and Homa Bay", "Every day", True),
    ("KDJ 654R", "Tipper", 14, "Machakos", "Athi River", "Mlolongo quarries to Nairobi, Kajiado and Machakos", "Monday to Saturday", True),
]
NAMES = ["Wekesa J.", "Kiprop D.", "Kamau M.", "Wanjiku N.", "Mutua P.", "Saitoti L.", "Otieno G.", "Muriuki S.",
         "Achieng R.", "Musyoka B."]


def add(apps, schema_editor):
    Doc = apps.get_model("store", "Doc")
    for i, (plate, kind, tonnes, county, town, routes, days, ins) in enumerate(SAMPLES):
        Doc.objects.update_or_create(coll="transporters", key=f"smptruck{i + 1:02d}", defaults={"data": {
            "name": NAMES[i], "phone": "", "type": kind, "cap": tonnes, "plate": plate, "county": county,
            "town": town, "routes": routes, "days": days, "ins": ins,
            "checks": {"logbook": "2026-12-01", "dl": "2026-12-01", "ins": "2026-12-01", "insp": "2026-12-01"},
            "status": "approved", "sample": True, "created": 1765000000000 - i * 1000}})


def remove(apps, schema_editor):
    apps.get_model("store", "Doc").objects.filter(coll="transporters", key__startswith="smptruck").delete()


class Migration(migrations.Migration):
    dependencies = [("store", "0002_clear_old_payee_name")]
    operations = [migrations.RunPython(add, remove)]
