import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from pay.models import Payment
from store.models import Doc

from .models import Profile


def signup(client, phone="0712345678", role="seller", **kw):
    return client.post("/account/signup/", {"name": "Wanjiku Kamau", "phone": phone, "role": role,
                                            "password": "shamba2026!", "password2": "shamba2026!", **kw})


@override_settings(MPESA_CALLBACK_TOKEN="")
class AccountTests(TestCase):
    def setUp(self):
        Doc.objects.create(coll="site", key="info", data={"name": "Shamba Yetu Lands", "free": "1", "vfee": "1000",
                                                          "p1": "500", "n1": "5"})
        Doc.objects.create(coll="listings", key="plot1", data={"title": "5 acres", "ref": "S034-AB12C", "review": "verified",
                                                               "county": "Kajiado", "area": "Kitengela"})

    def test_signup_and_login_with_phone(self):
        r = signup(self.client)
        self.assertRedirects(r, "/account/", fetch_redirect_response=False)
        p = Profile.objects.get()
        self.assertEqual((p.phone, p.role, p.user.username, p.user.is_staff), ("254712345678", "seller", "254712345678", False))
        self.assertEqual(signup(self.client.__class__(), phone="+254 712 345 678").status_code, 200)  # taken
        self.client.post("/account/logout/")
        r = self.client.post("/account/login/", {"phone": "0712 345 678", "password": "shamba2026!"})
        self.assertRedirects(r, "/account/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/account/"), "Karibu · Welcome back")
        self.assertEqual(self.client.get("/api/me").json(), {"staff": False, "member": True, "name": "Wanjiku Kamau"})

    def test_bad_signup_is_refused(self):
        r = self.client.post("/account/signup/", {"name": "", "phone": "123", "password": "a", "password2": "b"})
        self.assertContains(r, "valid Kenyan phone")
        self.assertFalse(get_user_model().objects.exists())

    def test_pages_need_login(self):
        for url in ["/account/", "/account/sell/land/", "/account/visit/plot1/"]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertTrue(r["Location"].startswith("/account/login/?next="), url)

    def test_member_posts_land_pending_then_needs_a_plan(self):
        signup(self.client)
        img = SimpleUploadedFile("a.jpg", b"\xff\xd8\xffdata", content_type="image/jpeg")
        r = self.client.post("/account/sell/land/", {"title": "2 acres near Juja", "kind": "sale", "price": "1200000",
                                                     "basis": "total price", "county": "Kiambu", "agree": "on",
                                                     "photos": [img]})
        self.assertRedirects(r, "/account/", fetch_redirect_response=False)
        d = Doc.objects.get(coll="listings", data__title="2 acres near Juja").data
        user = get_user_model().objects.get(username="254712345678")
        self.assertEqual((d["review"], d["owner"], d["phone"], d["price"]), ("pending", user.pk, "0712345678", 1200000))
        self.assertRegex(d["ref"], r"^S\d{3}-[A-Z0-9]{5}$")
        self.assertEqual(len(d["photos"]), 1)
        # pending posts stay hidden from the public site
        self.assertNotIn("2 acres near Juja", json.dumps(self.client.__class__().get("/api/db/listings").json()))
        # one free post: the next needs a plan
        r = self.client.post("/account/sell/produce/", {"crop": "Onions", "price": "80", "unit": "kg",
                                                        "county": "Kajiado", "agree": "on"})
        self.assertContains(r, "used your 1 free posts")
        self.assertContains(r, "SUB-STARTER-U%d" % user.pk)
        Payment.objects.create(reference=f"SUB-STARTER-U{user.pk}", amount=500, phone="254712345678", status="PAID",
                               receipt="SLK4PLAN01")
        r = self.client.post("/account/sell/produce/", {"crop": "Onions", "price": "80", "unit": "kg",
                                                        "county": "Kajiado", "agree": "on"})
        self.assertRedirects(r, "/account/", fetch_redirect_response=False)
        self.assertEqual(Doc.objects.get(coll="produce").data["review"], "pending")

    def test_member_cannot_write_through_the_api(self):
        signup(self.client)
        r = self.client.put("/api/db/listings/x", json.dumps({"title": "Spam"}), content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.get("/control/").status_code, 302)

    def test_remove_only_own_posts(self):
        signup(self.client)
        other = Doc.objects.create(coll="listings", key="theirs", data={"title": "Not mine", "owner": 999})
        self.assertEqual(self.client.post("/account/posts/land/theirs/remove/").status_code, 404)
        self.assertTrue(Doc.objects.filter(pk=other.pk).exists())

    @mock.patch("pay.mpesa.stk_push", return_value={"ok": True, "checkout_request_id": "ws_V1", "merchant_request_id": "m"})
    def test_book_visit_pay_and_it_is_confirmed(self, push):
        signup(self.client, role="buyer")
        r = self.client.post("/account/visit/plot1/", {"date": "2099-01-10", "time": "10:00", "people": "2"})
        order = Doc.objects.get(coll="orders")
        ref = order.data["payRef"]
        self.assertTrue(ref.startswith("VISIT-S034-AB12C-"))
        self.assertEqual(r["Location"], f"/pay/?amount=1000&ref={ref}")
        self.client.post("/pay/", {"amount": "1000", "ref": ref, "phone": "0712345678"})
        body = {"Body": {"stkCallback": {"CheckoutRequestID": "ws_V1", "ResultCode": 0, "CallbackMetadata": {"Item": [
            {"Name": "Amount", "Value": 1000}, {"Name": "MpesaReceiptNumber", "Value": "SLK4VISIT1"}]}}}}
        self.client.post("/pay/callback/", json.dumps(body), content_type="application/json")
        order.refresh_from_db()
        self.assertEqual((order.data["status"], order.data["code"], order.data["paid"]), ("confirmed", "SLK4VISIT1", True))
        page = self.client.get("/account/")
        self.assertContains(page, "Paid and confirmed")
        self.assertContains(page, "SLK4VISIT1")

    def test_pending_plot_cannot_be_booked(self):
        signup(self.client, role="buyer")
        Doc.objects.create(coll="listings", key="hidden", data={"title": "Hidden", "review": "pending"})
        self.assertEqual(self.client.get("/account/visit/hidden/").status_code, 404)

    def test_plan_prices_from_business_details_are_payable(self):
        Doc.objects.filter(coll="site").update(data={"p1": "700"})
        self.assertEqual(self.client.get("/pay/", {"amount": "700", "ref": "SUB-STARTER-U1"}).status_code, 200)
        self.assertEqual(self.client.get("/pay/", {"amount": "701", "ref": "SUB-STARTER-U1"}).status_code, 400)

    def test_team_sees_members_and_resets_password(self):
        signup(self.client)
        member = get_user_model().objects.get(username="254712345678")
        team = get_user_model().objects.create_user("team", password="pw123456", is_staff=True)
        c = self.client.__class__()
        c.force_login(team)
        self.assertContains(c.get("/control/members/"), "0712345678")
        c.post("/control/members/", {"id": member.pk, "do": "reset", "password": "newpass99"})
        member.refresh_from_db()
        self.assertTrue(member.check_password("newpass99"))
        c.post("/control/members/", {"id": team.pk, "do": "block"})       # staff cannot be blocked here
        team.refresh_from_db()
        self.assertTrue(team.is_active)
