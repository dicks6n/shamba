import json

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings

from .models import Asset, Doc


class StoreTests(TestCase):
    def setUp(self):
        Doc.objects.create(coll="listings", key="a", data={"title": "Open plot", "review": "verified"})
        Doc.objects.create(coll="listings", key="b", data={"title": "Waiting plot", "review": "pending"})
        Doc.objects.create(coll="orders", key="o1", data={"name": "Buyer", "phone": "0712"})
        self.staff = get_user_model().objects.create_user("team", password="pw", is_staff=True)

    def ids(self, coll):
        return sorted(d["id"] for d in self.client.get(f"/api/db/{coll}").json()["docs"])

    def test_home_page_shows_the_feed(self):
        r = self.client.get("/")
        self.assertContains(r, "Buy, sell and lease land in Kenya")
        self.assertContains(r, "How we check every plot")
        self.assertContains(r, "Machine-cut stones 9x9")
        self.assertContains(r, 'href="/sacco/"')

    def test_page_has_the_bridge_and_a_csrf_cookie(self):
        r = self.client.get("/explore/")
        self.assertContains(r, "window.claude = { use:")
        self.assertContains(r, "Shamba Yetu")
        self.assertIn("csrftoken", r.cookies)
        self.assertEqual(self.client.get("/locations.json")["Content-Type"], "application/json")

    def test_public_sees_only_approved_posts_and_no_orders(self):
        self.assertEqual(self.ids("listings"), ["a"])
        self.assertEqual(self.client.get("/api/db/listings/b").json(), {"exists": False, "data": None})
        self.assertEqual(self.client.get("/api/db/orders").status_code, 403)
        self.assertEqual(self.client.get("/api/db/secrets").status_code, 404)
        self.assertEqual(self.client.get("/api/me").json()["staff"], False)

    def test_public_cannot_write_or_upload(self):
        r = self.client.put("/api/db/listings/x", json.dumps({"title": "Spam"}), content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.delete("/api/db/listings/a").status_code, 403)
        img = SimpleUploadedFile("p.jpg", b"\xff\xd8\xff", content_type="image/jpeg")
        self.assertEqual(self.client.post("/api/assets", {"file": img}).status_code, 403)
        self.assertFalse(Doc.objects.filter(key="x").exists())

    def test_team_reads_everything_and_writes(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.ids("listings"), ["a", "b"])
        self.assertEqual(self.ids("orders"), ["o1"])
        self.client.put("/api/db/listings/c", json.dumps({"title": "New", "review": "pending"}), content_type="application/json")
        self.client.patch("/api/db/listings/c", json.dumps({"review": "verified"}), content_type="application/json")
        self.assertEqual(Doc.objects.get(key="c").data, {"title": "New", "review": "verified"})
        self.client.delete("/api/db/listings/c")
        self.assertFalse(Doc.objects.filter(key="c").exists())

    def test_team_upload_is_served(self):
        self.client.force_login(self.staff)
        img = SimpleUploadedFile("p.png", b"\x89PNG\r\n\x1a\nfake", content_type="image/png")
        d = self.client.post("/api/assets", {"file": img}).json()
        r = self.client.get(d["url"])
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/png"))
        bad = SimpleUploadedFile("x.html", b"<script>", content_type="text/html")
        self.assertEqual(self.client.post("/api/assets", {"file": bad}).status_code, 415)

    def test_csrf_is_enforced(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.staff)
        r = c.put("/api/db/listings/z", json.dumps({"title": "x"}), content_type="application/json")
        self.assertEqual(r.status_code, 403)

    def test_team_link_goes_to_login(self):
        self.assertEqual(self.client.get("/team/")["Location"], "/control/")


@override_settings(SITE_URL="https://example.pythonanywhere.com")
class SeedTests(TestCase):
    def test_seed_loads_once_with_photos_and_pay_link(self):
        call_command("load_seed", verbosity=0)
        self.assertEqual(Doc.objects.filter(coll="listings").count(), 8)
        self.assertEqual(Asset.objects.count(), 9)
        info = Doc.objects.get(coll="site", key="info").data
        self.assertEqual(info["payLink"], "https://example.pythonanywhere.com/pay/?amount={amount}&ref={ref}")
        self.assertEqual(self.client.get("/_blob/86941620a4a904ab4b95b71bf525e42a").status_code, 200)
        Doc.objects.filter(coll="listings").delete()
        call_command("load_seed", verbosity=0)          # site in use: nothing re-added
        self.assertEqual(Doc.objects.filter(coll="listings").count(), 0)
