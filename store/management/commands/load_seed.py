"""Load the starting listings, produce, lorries, site details and photos (data/seed.json).

Runs only on an empty site, so it never overwrites the team's work. Use --force to add any
missing starting documents again (existing ones are left alone).
"""
import json
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand

from store.models import Asset, Doc


class Command(BaseCommand):
    help = "Load the starting site data from data/seed.json"

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Add missing starting documents to a site in use")

    def handle(self, *args, force=False, **opts):
        base = Path(settings.BASE_DIR)
        seed = json.loads((base / "data" / "seed.json").read_text(encoding="utf-8"))
        if Doc.objects.exclude(coll="materials").exclude(key__startswith="smptruck").exclude(key__startswith="smpload").exclude(key__startswith="smptrip").exclude(key__startswith="smpfarm").exists() and not force:
            self.stdout.write("Site already has data; nothing loaded.")
            return
        for key, rel in seed["assets"].items():
            if not Asset.objects.filter(key=key).exists():
                with open(base / rel, "rb") as fh:
                    a = Asset(key=key, content_type="image/jpeg")
                    a.file.save(key + ".jpg", File(fh), save=True)
        added = 0
        for path, data in seed["docs"].items():
            coll, key = path.split("/", 1)
            if coll == "site" and key == "info" and settings.SITE_URL.startswith("https://"):
                data = {**data, "payLink": settings.SITE_URL + "/pay/?amount={amount}&ref={ref}"}
            _, made = Doc.objects.get_or_create(coll=coll, key=key, defaults={"data": data})
            added += made
        self.stdout.write(f"Loaded {added} documents and {len(seed['assets'])} photos.")
