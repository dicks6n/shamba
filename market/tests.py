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
        t = Doc.objects.get(coll="transporters", data__source="transport page")
        self.assertEqual((t.data["status"], t.data["cap"], t.data["checks"]), ("pending", 5, {}))


class StartALorry(TestCase):
    def setUp(self):
        Doc.objects.create(coll="produce", key="spuds", data={
            "crop": "Potatoes", "variety": "Shangi", "price": 2000, "unit": "bag (90 kg)", "county": "Nyandarua",
            "area": "Ol Kalou", "name": "Farmer Njeri", "phone": "0711111111"})
        Doc.objects.create(coll="transporters", key="truck1", data={
            "name": "Kamau Mwangi", "phone": "0733000222", "type": "Lorry (7 to 10 tonnes)", "cap": 9, "plate": "KDA123A",
            "county": "Nakuru", "status": "approved", "checks": {"logbook": 1, "dl": 1, "ins": 1, "id": 1}})
        Doc.objects.create(coll="transporters", key="truck2", data={"name": "Not checked", "phone": "0733999999",
                                                                   "cap": 5, "status": "pending"})

    def start(self):
        return self.client.post("/lorries/start/", {"produce": "spuds", "truck": "truck1", "qty": "20",
                                                    "drop": "Kitengela", "name": "Achieng", "phone": "0722000111"})

    def test_whole_flow(self):
        page = self.client.get("/lorries/start/?produce=spuds")
        self.assertContains(page, "Kamau")
        self.assertNotContains(page, "Not checked")
        self.assertNotContains(page, "0733000222")          # owner phone stays private
        r = self.start()
        self.assertEqual(r.status_code, 302)
        pool = Doc.objects.get(coll="pools", data__source="start page")
        x = pool.data
        self.assertEqual((x["status"], x["review"], x["capacity"], x["truckId"]), ("asked", "pending", 100, "truck1"))
        self.assertContains(self.client.get(r["Location"]), "Your lorry request is sent")
        # hidden from the public until the owner accepts
        self.assertNotContains(self.client.get("/lorries/"), "Potatoes Shangi")
        self.assertNotIn(pool.key, self.client.get("/api/db/pools").content.decode())
        # a stranger cannot accept
        owner_url = f"/lorries/{pool.key}/owner/"
        self.assertEqual(self.client.post(owner_url, {"do": "accept"}).status_code, 302)
        self.assertEqual(Doc.objects.get(coll="pools", data__source="start page").data["status"], "asked")
        self.assertEqual(self.client.get(owner_url + "?k=wrong").status_code, 302)
        # the owner logs in with the phone they registered and sees the job
        owner = get_user_model().objects.create_user("254733000222", password="pw-12345678")
        self.client.force_login(owner)
        self.assertContains(self.client.get("/lorries/mine/"), "Accept or say no")
        self.assertContains(self.client.get("/account/"), "1 new load")
        r = self.client.post(owner_url, {"do": "accept", "capacity": "100", "charge": "300", "off": "50",
                                         "leaves": "2099-02-01"})
        self.assertEqual(r.status_code, 302)
        x = Doc.objects.get(coll="pools", data__source="start page").data
        self.assertEqual((x["status"], x["review"], x["price1"], x["price2"], x["price3"]), ("open", "approved", 2300, 2250, 2200))
        starter = Doc.objects.get(coll="orders")
        self.assertEqual((starter.data["tier"], starter.data["price"]), (2, 2250))
        # now public; others can join
        self.client.logout()
        self.assertContains(self.client.get("/lorries/"), "Potatoes Shangi")
        self.client.post(f"/lorries/{pool.key}/", {"qty": "5", "drop": "Kitengela", "name": "Wafula", "phone": "0700111222"})
        self.client.force_login(owner)
        for o in Doc.objects.filter(coll="orders"):
            self.client.post(owner_url, {"do": "confirmed", "order": o.key})
        self.assertEqual(Doc.objects.get(coll="pools", data__source="start page").data["reserved"], 25)
        for step in ("loading", "road", "delivered"):
            self.client.post(owner_url, {"do": step})
            self.assertEqual(Doc.objects.get(coll="pools", data__source="start page").data["status"], step)

    def test_private_link_and_decline(self):
        self.start()
        pool = Doc.objects.get(coll="pools", data__source="start page")
        url = f"/lorries/{pool.key}/owner/?k={pool.data['ownerKey']}"
        self.assertContains(self.client.get(url), "Will you carry this load?")
        self.client.post(url, {"do": "decline", "k": pool.data["ownerKey"]})
        self.assertEqual(Doc.objects.get(coll="pools", data__source="start page").data["status"], "declined")

    def test_needs_a_checked_lorry(self):
        r = self.client.post("/lorries/start/", {"produce": "spuds", "truck": "truck2", "qty": "2", "drop": "X",
                                                 "name": "A", "phone": "0722000111"})
        self.assertContains(r, "Choose a lorry", status_code=400)


class SampleLorries(TestCase):
    def test_sample_lorries_with_kenyan_plates(self):
        import re
        trucks = Doc.objects.filter(coll="transporters", key__startswith="smptruck")
        self.assertEqual(trucks.count(), 10)
        for t in trucks:
            self.assertRegex(t.data["plate"], r"^K[A-Z]{2} \d{3}[A-Z]$")
            self.assertEqual(t.data["status"], "approved")
        r = self.client.get("/lorries/")
        self.assertContains(r, "KDA 412B")
        self.assertContains(r, "/lorries/start/?truck=smptruck01")
        self.assertNotContains(self.client.get("/lorries/?county=Kisumu"), "KDA 412B")
        self.assertContains(self.client.get("/lorries/start/?truck=smptruck03"), 'value="smptruck03" checked')


class OrdersAndPay(TestCase):
    def setUp(self):
        Doc.objects.create(coll="pools", key="lorryp", data={
            "crop": "Maize", "unit": "bag", "capacity": 100, "reserved": 0, "status": "open", "price1": 4000,
            "price2": 3900, "price3": 3800, "t2": 10, "t3": 40, "leaves": "2099-01-01", "drops": [{"name": "Kitengela"}]})

    def test_track_confirm_and_pay(self):
        r = self.client.post("/lorries/lorryp/", {"qty": "2", "drop": "Kitengela", "name": "Otieno", "phone": "0722000111"})
        o = Doc.objects.get(coll="orders")
        num = o.key[:6].upper()
        self.assertContains(self.client.get(r["Location"]), num)
        page = self.client.get(f"/orders/{o.key}/")
        self.assertContains(page, "Order sent")
        self.assertNotContains(page, "Pay KES")
        # cannot pay before it is confirmed
        ref = o.data["payRef"]
        self.assertContains(self.client.get(f"/pay/?amount=8000&ref={ref}"), "not valid", status_code=400)
        # find it by number and phone; a wrong phone finds nothing
        self.assertRedirects(self.client.get(f"/orders/?num={num.lower()}&phone=+254722000111"), f"/orders/{o.key}/")
        self.assertContains(self.client.get(f"/orders/?num={num}&phone=0700999999"), "could not find", status_code=400)
        # the team confirms; the buyer can pay exactly the total
        o.data = {**o.data, "status": "confirmed"}
        o.save()
        self.assertContains(self.client.get(f"/orders/{o.key}/"), "Pay KES 8,000 with M-Pesa")
        self.assertContains(self.client.get(f"/pay/?amount=8000&ref={ref}"), "Order")
        self.assertContains(self.client.get(f"/pay/?amount=10&ref={ref}"), "not valid", status_code=400)
        # M-Pesa says paid: order is paid and the lorry counts it
        from pay.models import Payment
        from pay.views import after_paid
        qp = Payment.objects.create(amount=8000, phone="254722000111", reference=ref, status="PAID", receipt="QAB12CD")
        after_paid(qp)
        o.refresh_from_db()
        self.assertEqual((o.data["status"], o.data["paid"], o.data["code"]), ("paid", True, "QAB12CD"))
        self.assertEqual(Doc.objects.get(key="lorryp").data["reserved"], 2)
        self.assertContains(self.client.get(f"/orders/{o.key}/"), "Payment received (QAB12CD)")

    def test_sample_loads_have_lorries(self):
        self.assertEqual(Doc.objects.get(key="smpload01").data["status"], "loading")
        self.assertIn("KCB 233L", Doc.objects.get(key="smpload01").data["truck"])
        self.assertContains(self.client.get("/lorries/"), "Loading now")


class NearMe(TestCase):
    def setUp(self):
        Doc.objects.create(coll="farmers", key="uX", data={"name": "Jane Wanjiru", "crops": "Kale", "lat": -1.2900,
                                                         "lng": 36.8200, "show": True, "phone": "0711222333"})
        Doc.objects.create(coll="farmers", key="uY", data={"name": "Hidden Farmer", "lat": -1.29, "lng": 36.82, "show": False})
        Doc.objects.create(coll="farmers", key="uZ", data={"name": "Far Farmer", "lat": -0.30, "lng": 36.08, "show": True})

    def test_geo(self):
        from market import geo
        self.assertAlmostEqual(geo.km((-1.2864, 36.8172), (-4.0435, 39.6682)), 440, delta=10)   # Nairobi to Mombasa
        self.assertIsNone(geo.point("51.5", "-0.1"))                                             # London: not Kenya
        b = geo.blur((-1.234567, 36.765432))
        self.assertLess(geo.km(b, (-1.234567, 36.765432)), 0.4)

    def test_farmers_within_radius_and_private(self):
        r = self.client.get("/near/?lat=-1.2864&lng=36.8172&r=10&what=farmers")
        self.assertContains(r, "Jane Wanjiru")
        self.assertNotContains(r, "Hidden Farmer")
        self.assertNotContains(r, "Far Farmer")
        self.assertNotContains(r, "0711222333")                   # phone only for members
        self.assertNotContains(r, "-1.29,")                       # exact spot never in the page
        self.assertContains(r, "under 1 km away")
        self.assertContains(r, "Log in to call")
        u = get_user_model().objects.create_user("254700000009", password="pw-12345678")
        self.client.force_login(u)
        self.assertContains(self.client.get("/near/?lat=-1.2864&lng=36.8172&r=10&what=farmers"), "tel:0711222333")
        self.assertContains(self.client.get("/near/?lat=-1.2864&lng=36.8172&r=200&what=farmers"), "Far Farmer")
        self.assertEqual(self.client.get("/api/db/farmers").status_code, 403)

    def test_county_fallback_and_sample_lorries(self):
        r = self.client.get("/near/?county=Nairobi&r=25&what=lorries")
        self.assertContains(r, "Empty lorry looking for a load")
        self.assertContains(r, "Kongowea")   # the Mombasa to Nairobi empty refrigerated truck ends in Nairobi

    def test_farm_profile_and_trip(self):
        u = get_user_model().objects.create_user("254733000222", password="pw-12345678", first_name="Kamau")
        self.client.force_login(u)
        r = self.client.post("/near/me/", {"name": "Kamau", "crops": "Maize"})
        self.assertContains(r, "Put your farm on the map", status_code=400)
        self.client.post("/near/me/", {"name": "Kamau", "crops": "Maize", "show": "1", "at_lat": "-0.30", "at_lng": "36.08",
                                       "at_acc": "6", "at_how": "gps", "at_place": "Lanet"})
        x = Doc.objects.get(coll="farmers", key=f"u{u.pk}").data
        self.assertEqual((x["lat"], x["lng"], x["acc"], x["spot"]), (-0.3, 36.08, 6, "Lanet"))
        # a registered, approved lorry under the same phone can post a trip and update its spot
        Doc.objects.create(coll="transporters", key="mytruck", data={"name": "Kamau", "phone": "0733000222",
                                                                     "status": "approved", "plate": "KDB 111A"})
        self.client.post("/lorries/trip/new/", {"kind": "empty", "truck": "mytruck", "date": "2099-01-01",
                                                "from_lat": "-1.2869", "from_lng": "36.8306", "from_place": "Wakulima",
                                                "to_lat": "-0.30", "to_lng": "36.08", "to_place": "Nakuru"})
        t = Doc.objects.get(coll="trips", data__truckId="mytruck")
        self.assertEqual((t.data["fromSpot"], t.data["toLat"], t.data["status"]), ("Wakulima", -0.3, "open"))
        self.client.post("/lorries/truck/mytruck/here/", {"here_lat": "-0.31", "here_lng": "36.07", "here_acc": "9"})
        self.assertEqual(Doc.objects.get(key="mytruck").data["lat"], -0.31)
        self.client.post(f"/lorries/trip/{t.key}/close/")
        self.assertEqual(Doc.objects.get(key=t.key).data["status"], "closed")

    def test_map_files(self):
        self.assertEqual(self.client.get("/map/leaflet.js")["Content-Type"], "application/javascript")
        self.assertEqual(self.client.get("/map/nope.js").status_code, 404)
