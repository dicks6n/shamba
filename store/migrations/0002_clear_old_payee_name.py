from django.db import migrations


def clear(apps, schema_editor):
    """The till's name is not Delight Care Plus: clear it so the business name shows instead."""
    Doc = apps.get_model("store", "Doc")
    for d in Doc.objects.filter(coll="site", key="info"):
        if (d.data or {}).get("tillName", "").strip().lower() == "delight care plus":
            d.data = {**d.data, "tillName": ""}
            d.save(update_fields=["data"])


class Migration(migrations.Migration):
    dependencies = [("store", "0001_initial")]
    operations = [migrations.RunPython(clear, migrations.RunPython.noop)]
