from django.contrib.auth import get_user_model
from django.test import TestCase

from members.models import Profile
from store.models import Doc


class MaterialsTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.buyer = User.objects.create_user("254711000001", password="pass-12345", first_name="Achieng")
        Profile.objects.create(user=self.buyer, phone="254711000001", role="buyer")
        self.seller = User.objects.create_user("254711000002", password="pass-12345", first_name="Mutua")
        Profile.objects.create(user=self.seller, phone="254711000002", role="seller")
        self.staff = User.objects.create_user("team", password="pass-12345", is_staff=True)

    def test_samples_and_filters(self):
        r = self.client.get("/materials/")
        self.assertContains(r, "Machine-cut stones 9x9")
        r = self.client.get("/materials/?cat=quarry")
        self.assertContains(r, "Red murram")
        self.assertNotContains(r, "Cement 42.5N")
        r = self.client.get("/materials/?cat=cement")
        self.assertContains(r, "Cement 42.5N")
        self.assertNotContains(r, "Red murram")
        self.assertContains(self.client.get("/materials/smpmat01/"), "Log in to order")

    def test_post_then_approve_then_order(self):
        self.client.force_login(self.seller)
        r = self.client.post("/account/sell/materials/", {
            "cat": "ballast", "title": "Blue ballast Athi River", "price": "2400", "unit": "tonne",
            "county": "Machakos", "delivery": "both", "agree": "on"})
        self.assertRedirects(r, "/account/", fetch_redirect_response=False)
        d = Doc.objects.get(coll="materials", data__title="Blue ballast Athi River")
        self.assertEqual(d.data["review"], "pending")
        self.assertTrue(d.data["ref"].startswith("M"))
        self.client.logout()
        self.assertNotContains(self.client.get("/materials/"), "Blue ballast Athi River")
        self.assertEqual(self.client.get(f"/materials/{d.key}/").status_code, 404)
        self.assertNotIn(d.key, self.client.get("/api/db/materials").content.decode())
        self.client.force_login(self.staff)
        self.assertContains(self.client.get("/control/materials/?show=pending"), "Blue ballast Athi River")
        self.client.post(f"/control/materials/{d.key}/do/", {"do": "approve"})
        self.client.force_login(self.buyer)
        self.assertContains(self.client.get("/materials/"), "Blue ballast Athi River")
        r = self.client.post(f"/materials/{d.key}/", {"qty": "10", "mode": "delivery", "county": "Nairobi",
                                                     "address": "Ruai, near the market"})
        self.assertRedirects(r, "/account/", fetch_redirect_response=False)
        o = Doc.objects.get(coll="orders", data__kind="material")
        self.assertEqual(o.data["total"], 24000)
        self.assertEqual(o.data["supplierOwner"], self.seller.pk)
        self.assertContains(self.client.get("/account/"), "Blue ballast Athi River")
        self.client.force_login(self.staff)
        self.assertContains(self.client.get("/control/orders/?tab=material"), "Ruai, near the market")

    def test_order_needs_login_and_address(self):
        r = self.client.post("/materials/smpmat01/", {"qty": "8", "mode": "delivery"})
        self.assertRedirects(r, "/account/login/?next=/materials/smpmat01/", fetch_redirect_response=False)
        self.client.force_login(self.buyer)
        r = self.client.post("/materials/smpmat01/", {"qty": "8", "mode": "delivery", "address": ""})
        self.assertContains(r, "Tell us where to deliver")
        r = self.client.post("/materials/smpmat01/", {"qty": "2", "mode": "pickup"})
        self.assertContains(r, "smallest order")
