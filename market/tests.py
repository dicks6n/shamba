from django.contrib.auth import get_user_model
from django.test import TestCase

from store.models import Doc


class SimplePages(TestCase):
    def setUp(self):
        Doc.objects.create(coll="listings", key="plot1", data={
            "title": "2 acres in Kitengela", "kind": "sale", "price": 1500000, "county": "Kajiado", "size": 2,
            "unit": "acres", "ref": "L1", "photos": ["abc"], "status": "available",
            "checks": {"visit": "2026-01-01", "search": "x", "docs": "x", "kyc": "x"}})
        Doc.objects.create(coll="listings", key="plot2", data={
            "title": "Tea to lease", "kind": "lease", "price": 30000, "basis": "per acre per year", "county": "Kericho"})
        Doc.objects.create(coll="listings", key="hidden", data={"title": "Secret plot", "review": "pending", "county": "Kajiado"})
        Doc.objects.create(coll="produce", key="maize", data={
            "crop": "Maize", "variety": "White", "price": 4300, "unit": "bag", "min": 2, "county": "Trans Nzoia"})
        Doc.objects.create(coll="pools", key="lorry1", data={
            "crop": "Maize", "unit": "bag", "capacity": 100, "reserved": 0, "status": "open", "price1": 4300,
            "price2": 4100, "price3": 3900, "t2": 10, "t3": 40, "leaves": "2099-01-01",
            "drops": [{"name": "Kitengela", "where": "Bus park"}]})

    def test_land_list_filters(self):
        r = self.client.get("/land/")
        self.assertContains(r, "2 acres in Kitengela")
        self.assertContains(r, "Tea to lease")
        self.assertNotContains(r, "Secret plot")
        r = self.client.get("/land/?kind=lease")
        self.assertNotContains(r, "2 acres in Kitengela")
        r = self.client.get("/land/?verified=1")
        self.assertContains(r, "2 acres in Kitengela")
        self.assertNotContains(r, "Tea to lease")
        r = self.client.get("/land/?county=Kericho&max=500000")
        self.assertContains(r, "Tea to lease")
        self.assertNotContains(r, "2 acres in Kitengela")

    def test_land_detail(self):
        r = self.client.get("/land/plot1/")
        self.assertContains(r, "Book a visit to see it")
        self.assertContains(r, "/account/visit/plot1/")
        self.assertContains(r, "Checked by our team")
        self.assertEqual(self.client.get("/land/hidden/").status_code, 404)
        self.assertEqual(self.client.get("/land/nothing/").status_code, 404)

    def test_old_land_page_moved_to_explore(self):
        self.assertContains(self.client.get("/explore/"), "window.claude")

    def test_produce_order_as_guest(self):
        self.assertContains(self.client.get("/produce/"), "Maize White")
        r = self.client.post("/produce/maize/", {"qty": "1", "mode": "deliver", "county": "Nairobi", "place": "Gate",
                                                 "btype": "home", "name": "Wanjiru", "phone": "0712345678"})
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "smallest order", status_code=400)
        r = self.client.post("/produce/maize/", {"qty": "5", "mode": "deliver", "county": "Nairobi", "place": "Gate",
                                                 "btype": "school", "org": "", "name": "Wanjiru", "phone": "0712345678"})
        self.assertContains(r, "name of the school", status_code=400)
        r = self.client.post("/produce/maize/", {"qty": "5", "mode": "deliver", "county": "Nairobi", "place": "Moi School gate",
                                                 "btype": "school", "org": "Moi School", "often": "Every week",
                                                 "name": "Wanjiru", "phone": "0712345678"})
        self.assertEqual(r.status_code, 302)
        o = Doc.objects.get(coll="orders")
        self.assertEqual(o.data["kind"], "basket")
        self.assertEqual(o.data["total"], 5 * 4300)
        self.assertEqual(o.data["items"][0]["id"], "maize")
        self.assertEqual(o.data["status"], "pending")
        self.assertContains(self.client.get(r["Location"]), "Your order is in")

    def test_join_lorry_and_team_confirms(self):
        self.assertContains(self.client.get("/lorries/"), "Join this lorry")
        r = self.client.post("/lorries/lorry1/", {"qty": "500", "drop": "Kitengela", "name": "Otieno", "phone": "0722000111"})
        self.assertContains(r, "Only 100", status_code=400)
        r = self.client.post("/lorries/lorry1/", {"qty": "12", "drop": "Kitengela", "name": "Otieno", "phone": "0722000111"})
        self.assertEqual(r.status_code, 302)
        o = Doc.objects.get(coll="orders")
        self.assertEqual((o.data["poolId"], o.data["qty"], o.data["tier"], o.data["price"]), ("lorry1", 12, 2, 4100))
        self.assertContains(self.client.get(r["Location"]), "You have joined the lorry")
        staff = get_user_model().objects.create_user("team", password="pw-12345678", is_staff=True)
        self.client.force_login(staff)
        self.client.post(f"/control/orders/{o.key}/do/", {"do": "status", "value": "confirmed"})
        self.assertEqual(Doc.objects.get(coll="pools", key="lorry1").data["reserved"], 12)

    def test_full_lorry_takes_no_one(self):
        p = Doc.objects.get(key="lorry1")
        p.data = {**p.data, "reserved": 100}
        p.save()
        r = self.client.post("/lorries/lorry1/", {"qty": "1", "drop": "Kitengela", "name": "A", "phone": "0722000111"})
        self.assertContains(r, "not taking more buyers", status_code=400)

    def test_transport_register(self):
        r = self.client.post("/transport/", {"name": "Kamau", "phone": "0733000222", "cap": "5", "county": "Nakuru",
                                             "routes": "Nakuru to Nairobi"})
        self.assertContains(r, "Tick the box", status_code=400)
        r = self.client.post("/transport/", {"name": "Kamau", "phone": "0733000222", "cap": "5", "county": "Nakuru",
                                             "routes": "Nakuru to Nairobi", "type": "Lorry (7 to 10 tonnes)", "agree": "1"})
        self.assertContains(r, "we have your details")
        t = Doc.objects.get(coll="transporters")
        self.assertEqual((t.data["status"], t.data["cap"], t.data["checks"]), ("pending", 5, {}))
