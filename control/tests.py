from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from pay.models import Payment
from store.models import Asset, Doc


class ControlTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("team", password="pw123456", is_staff=True)
        self.plot = Doc.objects.create(coll="listings", key="p1", data={"title": "Plot A", "review": "pending", "price": 500000})
        Doc.objects.create(coll="produce", key="f1", data={"crop": "Maize", "review": "pending"})
        Doc.objects.create(coll="orders", key="o1", data={"kind": "visit", "name": "Ann", "code": "SLK4ABC123", "status": "pending"})
        Doc.objects.create(coll="orders", key="o2", data={"kind": "basket", "name": "School", "status": "pending", "items": [{"qty": 2, "crop": "Maize"}]})
        Doc.objects.create(coll="transporters", key="t1", data={"name": "Lorry Joe", "status": "pending"})
        Payment.objects.create(reference="VISIT-S1", amount=1000, phone="254712345678", status="PAID", receipt="SLK4ABC123")

    def test_needs_team_login(self):
        self.assertRedirects(self.client.get("/control/"), "/control/login/?next=/control/", fetch_redirect_response=False)
        visitor = get_user_model().objects.create_user("buyer", password="pw123456")
        self.client.force_login(visitor)
        self.assertEqual(self.client.get("/control/land/").status_code, 302)

    def test_login_page_and_sign_in(self):
        self.assertContains(self.client.get("/control/login/"), "Sign in")
        r = self.client.post("/control/login/", {"username": "team", "password": "pw123456", "next": "/control/"})
        self.assertRedirects(r, "/control/", fetch_redirect_response=False)

    def test_every_page_opens(self):
        self.client.force_login(self.staff)
        for url in ["/control/", "/control/land/", "/control/land/?show=pending", "/control/produce/", "/control/lorries/",
                    "/control/orders/", "/control/orders/?tab=basket", "/control/visits/", "/control/transporters/",
                    "/control/payments/", "/control/site/", "/control/team/", "/control/land/new/", "/control/land/p1/",
                    "/control/produce/f1/", "/control/lorries/new/", "/control/transporters/t1/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertContains(self.client.get("/control/visits/"), "Paid KES 1000 by Pay now")
        Doc.objects.filter(key="o1").update(data={"kind": "visit", "name": "Ann", "phone": "0712 345 678", "status": "pending"})
        self.assertContains(self.client.get("/control/visits/"), "https://wa.me/254712345678")

    def test_checks_verify_a_plot(self):
        self.client.force_login(self.staff)
        url = "/control/land/p1/do/"
        self.client.post(url, {"do": "checks", "c_visit": "on", "c_search": "on"})
        self.plot.refresh_from_db()
        self.assertEqual(self.plot.data["review"], "pending")
        self.client.post(url, {"do": "checks", "c_visit": "on", "c_search": "on", "c_docs": "on", "c_kyc": "on"})
        self.plot.refresh_from_db()
        self.assertEqual(self.plot.data["review"], "verified")
        self.assertEqual(set(self.plot.data["checks"]), {"visit", "search", "docs", "kyc"})

    def test_quick_actions(self):
        self.client.force_login(self.staff)
        self.client.post("/control/produce/f1/do/", {"do": "approve"})
        self.assertEqual(Doc.objects.get(key="f1").data["review"], "approved")
        self.client.post("/control/visits/o1/do/", {"do": "status", "value": "confirmed"})
        self.assertEqual(Doc.objects.get(key="o1").data["status"], "confirmed")
        r = self.client.post("/control/transporters/t1/do/", {"do": "approve_truck"})
        self.assertEqual(Doc.objects.get(key="t1").data["status"], "pending")      # checks missing
        self.client.post("/control/land/p1/do/", {"do": "delete", "next": "https://evil.example/"})
        self.assertFalse(Doc.objects.filter(key="p1").exists())

    def test_add_plot_with_photo(self):
        self.client.force_login(self.staff)
        img = SimpleUploadedFile("a.jpg", b"\xff\xd8\xffdata", content_type="image/jpeg")
        r = self.client.post("/control/land/new/", {"title": "New plot", "kind": "sale", "price": "750000",
                                                    "status": "available", "feats": "Water\nPower", "photos": [img]})
        self.assertRedirects(r, "/control/land/", fetch_redirect_response=False)
        d = Doc.objects.get(coll="listings", data__title="New plot").data
        self.assertEqual((d["price"], d["review"], d["feats"]), (750000, "pending", ["Water", "Power"]))
        self.assertTrue(Asset.objects.filter(key=d["photos"][0]).exists())

    def test_site_details_and_team(self):
        self.client.force_login(self.staff)
        self.client.post("/control/site/", {"name": "Shamba Yetu Lands", "phone": "0712 345 678", "vfee": "1000"})
        self.assertEqual(Doc.objects.get(coll="site", key="info").data["phone"], "0712 345 678")
        self.client.post("/control/team/", {"do": "add", "username": "mary", "password": "longpass1"})
        self.assertTrue(get_user_model().objects.get(username="mary").is_staff)

    def test_public_cannot_post_actions(self):
        r = self.client.post("/control/land/p1/do/", {"do": "delete"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Doc.objects.filter(key="p1").exists())
