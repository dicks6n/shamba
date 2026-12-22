import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from members.models import Profile
from pay.models import Payment
from pay.views import handle_callback
from store.models import Doc

from .models import Card, Entry, Loan, Member, Sale
from . import services


def paid_cb(qp, amount, receipt):
    qp.checkout_request_id = f"ws_{qp.pk}"
    qp.save()
    return {"CheckoutRequestID": qp.checkout_request_id, "ResultCode": 0, "CallbackMetadata": {"Item": [
        {"Name": "Amount", "Value": amount}, {"Name": "MpesaReceiptNumber", "Value": receipt}]}}


class SaccoTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.u = User.objects.create_user("254722000001", password="pass-12345", first_name="Wanjiru")
        Profile.objects.create(user=self.u, phone="254722000001", role="seller")
        self.staff = User.objects.create_user("team", password="pass-12345", is_staff=True)

    def join(self):
        self.client.force_login(self.u)
        r = self.client.post("/sacco/join/", {"id_number": "12345678", "kin": "Kamau", "kin_phone": "0700000000",
                                              "agree": "on"})
        self.assertRedirects(r, "/sacco/", fetch_redirect_response=False)
        return Member.objects.get(user=self.u)

    def test_public_page_and_join(self):
        self.assertContains(self.client.get("/sacco/"), "Save as you sell")
        m = self.join()
        self.assertEqual(m.status, "active")
        self.assertTrue(m.number.startswith("SY"))
        self.assertContains(self.client.get("/sacco/"), m.number)
        self.assertContains(self.client.get("/account/"), "Loan limit")

    def test_joining_fee_activates_on_payment(self):
        Doc.objects.update_or_create(coll="site", key="info", defaults={"data": {"saccoFee": "500"}})
        self.client.force_login(self.u)
        r = self.client.post("/sacco/join/", {"agree": "on"})
        self.assertIn("/pay/?amount=500&ref=JOIN-SY", r["Location"])
        m = Member.objects.get(user=self.u)
        self.assertEqual(m.status, "pending")
        ref = r["Location"].split("ref=")[1]
        qp = Payment.objects.create(reference=ref, amount=500, phone="254722000001")
        handle_callback(paid_cb(qp, 500, "QJA1"))
        m.refresh_from_db()
        self.assertEqual(m.status, "active")

    def test_save_by_mpesa_records_once(self):
        m = self.join()
        r = self.client.post("/sacco/save/", {"amount": "2750"})
        self.assertIn("/pay/?amount=2750&ref=SAVE-", r["Location"])
        self.assertEqual(self.client.get(r["Location"]).status_code, 200)   # any amount allowed for savings
        ref = r["Location"].split("ref=")[1]
        qp = Payment.objects.create(reference=ref, amount=2750, phone="254722000001")
        cb = paid_cb(qp, 2750, "QSV1")
        handle_callback(cb)
        handle_callback(cb)
        self.assertEqual(m.savings(), 2750)
        self.assertEqual(Entry.objects.count(), 1)

    def test_odd_amount_still_refused_for_other_refs(self):
        self.assertEqual(self.client.get("/pay/?amount=2751&ref=VISIT-X-1").status_code, 400)
        self.assertEqual(self.client.get("/pay/?amount=999999&ref=SAVE-SY00001-AAAAA").status_code, 400)

    def test_sales_raise_the_limit_and_loan_flow(self):
        m = self.join()
        m.joined = timezone.now() - timedelta(days=200)
        m.save()
        Entry.objects.create(member=m, kind="deposit", amount=10000)
        st = services.standing(m)
        self.assertTrue(st["can_borrow"])
        self.assertEqual(st["limit"], 30000)
        # a plot this member posted is marked sold, and their materials are delivered
        Doc.objects.create(coll="listings", key="p1", data={"owner": self.u.pk, "title": "Plot", "price": 400000,
                                                            "basis": "total price", "status": "sold"})
        Doc.objects.create(coll="orders", key="o1", data={"kind": "material", "supplierOwner": self.u.pk,
                                                          "qty": 10, "unit": "tonne", "title": "Ballast",
                                                          "total": 24000, "status": "delivered"})
        services.sync_sales([m])
        self.assertEqual(Sale.objects.filter(member=m).count(), 2)
        st = services.standing(m)
        self.assertEqual(st["sales6"], 424000)
        self.assertEqual(st["limit"], 30000 + 106000)
        self.assertGreater(st["score"], 0)
        # apply
        r = self.client.post("/sacco/loan/", {"amount": "50000", "months": "5", "purpose": "Tipper deposit"})
        loan = Loan.objects.get()
        self.assertEqual(loan.status, "applied")
        self.assertEqual(loan.total, 50000 + 3750)
        self.assertFalse(services.standing(m)["can_borrow"])
        # team approves and sends
        self.client.force_login(self.staff)
        self.assertContains(self.client.get("/control/sacco/"), "Tipper deposit")
        self.client.post(f"/control/sacco/loan/{loan.pk}/", {"do": "approve", "amount": "40000"})
        self.client.post(f"/control/sacco/loan/{loan.pk}/", {"do": "disburse", "receipt": "QDS1"})
        loan.refresh_from_db()
        self.assertEqual((loan.status, loan.amount), ("disbursed", 40000))
        self.assertEqual(loan.balance(), 43000)
        # savings held as security
        self.assertEqual(services.standing(m)["can_withdraw"], 0)
        # member repays by M-Pesa
        self.client.force_login(self.u)
        r = self.client.post(f"/sacco/loan/{loan.pk}/repay/", {"amount": "43000"})
        ref = r["Location"].split("ref=")[1]
        qp = Payment.objects.create(reference=ref, amount=43000, phone="254722000001")
        handle_callback(paid_cb(qp, 43000, "QRP1"))
        loan.refresh_from_db()
        self.assertEqual(loan.status, "repaid")
        self.assertEqual(services.standing(m)["can_withdraw"], 10000)

    def test_limits_and_withdrawal(self):
        m = self.join()
        r = self.client.post("/sacco/loan/", {"amount": "1000", "months": "2", "purpose": "x"})
        self.assertContains(r, "months as a member", status_code=400)
        self.assertEqual(Loan.objects.count(), 0)
        Entry.objects.create(member=m, kind="deposit", amount=3000)
        self.client.post("/sacco/withdraw/", {"amount": "5000"})
        self.assertEqual(Entry.objects.filter(kind="withdrawal").count(), 0)
        self.client.post("/sacco/withdraw/", {"amount": "1000"})
        w = Entry.objects.get(kind="withdrawal")
        self.assertEqual(m.savings(), 2000)
        self.client.force_login(self.staff)
        self.client.post(f"/control/sacco/entry/{w.pk}/", {"do": "reject"})
        self.assertEqual(m.savings(), 3000)

    def test_team_pages_and_manual_records(self):
        m = self.join()
        self.assertEqual(self.client.get("/control/sacco/").status_code, 302)
        self.client.force_login(self.staff)
        self.client.post(f"/control/sacco/m/{m.pk}/", {"do": "deposit", "amount": "1500", "receipt": "BANK1"})
        self.client.post(f"/control/sacco/m/{m.pk}/", {"do": "sale", "amount": "80000", "note": "Maize to NCPB"})
        self.assertEqual(m.savings(), 1500)
        services.sync_sales([m])     # manual sales survive a sync
        self.assertEqual(m.sales_since(30), 80000)
        r = self.client.get(f"/control/sacco/m/{m.pk}/")
        self.assertContains(r, "Maize to NCPB")
        self.assertContains(self.client.get("/control/site/"), "Loan interest")


class BankingTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.a = User.objects.create_user("254722000011", password="pass-12345", first_name="Akinyi")
        self.b = User.objects.create_user("254722000022", password="pass-12345", first_name="Baraka")
        self.staff = User.objects.create_user("team", password="pass-12345", is_staff=True)
        self.ma = services.join(self.a)
        self.mb = services.join(self.b)
        self.ma.set_pin("4826")
        Entry.objects.create(member=self.ma, kind="deposit", amount=50000)
        self.client.force_login(self.a)

    def test_send_money_by_account_number_or_phone(self):
        r = self.client.post("/sacco/send/", {"to": self.mb.number, "amount": "3000", "pin": "4826"})
        self.assertRedirects(r, "/sacco/", fetch_redirect_response=False)
        self.client.post("/sacco/send/", {"to": "0722000022", "amount": "1000", "pin": "4826"})
        self.assertEqual(self.ma.savings(), 46000)
        self.assertEqual(self.mb.savings(), 4000)
        r = self.client.post("/sacco/send/", {"to": self.mb.number, "amount": "100", "pin": "0000"})
        self.assertContains(r, "Wrong PIN", status_code=400)
        r = self.client.post("/sacco/send/", {"to": self.mb.number, "amount": "999999", "pin": "4826"})
        self.assertContains(r, "You can send up to", status_code=400)
        r = self.client.post("/sacco/send/", {"to": "SY99999", "amount": "100", "pin": "4826"})
        self.assertContains(r, "No member", status_code=400)
        self.assertEqual(self.mb.savings(), 4000)

    def test_cards_lock_limit_and_reveal(self):
        self.client.post("/sacco/cards/", {"label": "House", "colour": "gold", "limit": "5000"})
        c = Card.objects.get(member=self.ma)
        self.assertEqual(len(c.number), 16)
        self.assertTrue(c.number.startswith("9254"))
        r = self.client.get("/sacco/cards/")
        self.assertContains(r, c.masked)
        self.assertNotContains(r, c.spaced)
        r = self.client.post(f"/sacco/cards/{c.pk}/", {"do": "reveal", "pin": "4826"})
        self.assertContains(r, c.spaced)
        self.client.post(f"/sacco/cards/{c.pk}/", {"do": "freeze"})
        c.refresh_from_db()
        self.assertEqual(c.status, "frozen")
        with self.assertRaises(services.BankError):
            services.card_pay(c, 100, "4826", "test")
        self.client.post(f"/sacco/cards/{c.pk}/", {"do": "unfreeze"})
        c.refresh_from_db()
        services.card_pay(c, 4000, "4826", "test")
        with self.assertRaises(services.BankError):
            services.card_pay(c, 2000, "4826", "test")      # over the daily limit
        self.assertEqual(self.ma.savings(), 46000)

    def test_pay_for_materials_by_card_then_refund_or_credit(self):
        c = services.new_card(self.ma, limit=100000)
        seller_user = self.b
        Doc.objects.create(coll="materials", key="mat1", data={"cat": "ballast", "title": "Ballast", "price": 2000,
                                                               "unit": "tonne", "review": "approved",
                                                               "owner": seller_user.pk, "county": "Machakos"})
        r = self.client.post("/materials/mat1/", {"qty": "5", "mode": "pickup", "pay": "card", "card": c.pk,
                                                  "pin": "1111"})
        self.assertContains(r, "Wrong PIN")
        self.assertFalse(Doc.objects.filter(coll="orders").exists())
        r = self.client.post("/materials/mat1/", {"qty": "5", "mode": "pickup", "pay": "card", "card": c.pk,
                                                  "pin": "4826"})
        self.assertRedirects(r, "/account/", fetch_redirect_response=False)
        o = Doc.objects.get(coll="orders")
        self.assertEqual(o.data["paidBy"], "card")
        self.assertEqual(self.ma.savings(), 40000)
        self.client.force_login(self.staff)
        self.client.post(f"/control/orders/{o.key}/do/", {"do": "status", "value": "delivered"})
        self.assertEqual(self.mb.savings(), 10000)                 # supplier paid into their Sacco account
        self.client.post(f"/control/orders/{o.key}/do/", {"do": "status", "value": "delivered"})
        self.assertEqual(self.mb.savings(), 10000)                 # only once
        # a second order, cancelled: refunded
        self.client.force_login(self.a)
        self.client.post("/materials/mat1/", {"qty": "1", "mode": "pickup", "pay": "card", "card": c.pk, "pin": "4826"})
        o2 = Doc.objects.filter(coll="orders").exclude(key=o.key).get()
        self.client.force_login(self.staff)
        self.client.post(f"/control/orders/{o2.key}/do/", {"do": "status", "value": "cancelled"})
        self.assertEqual(self.ma.savings(), 40000)

    def test_statement_and_csv(self):
        services.send(self.ma, self.mb.number, 2500, "4826", "seeds")
        r = self.client.get("/sacco/statement/")
        self.assertContains(r, "Money sent")
        self.assertContains(r, "47,500")
        r = self.client.get("/sacco/statement/?csv=1")
        self.assertEqual(r["Content-Type"], "text/csv")
        self.assertIn("Money sent", r.content.decode())

    def test_pin_rules(self):
        self.client.force_login(self.b)
        r = self.client.post("/sacco/pin/", {"new": "1234", "new2": "1234"})
        self.assertContains(r, "harder to guess", status_code=400)
        self.client.post("/sacco/pin/", {"new": "5093", "new2": "5093"})
        self.mb.refresh_from_db()
        self.assertTrue(self.mb.check_pin("5093"))
        r = self.client.post("/sacco/pin/", {"password": "wrong", "new": "6021", "new2": "6021"})
        self.assertContains(r, "password is wrong", status_code=400)

    def test_bank_pages_render(self):
        for url in ("/sacco/", "/sacco/save/", "/sacco/send/", "/sacco/withdraw/", "/sacco/loan/", "/sacco/pin/",
                    "/sacco/cards/", "/sacco/statement/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)


class SaveWithMpesa(TestCase):
    def test_save_goes_to_mpesa_and_lands_in_savings(self):
        from unittest import mock
        from django.contrib.auth import get_user_model
        from pay.models import Payment
        from pay.views import after_paid
        from sacco import services
        from sacco.models import Member
        u = get_user_model().objects.create_user("254722000111", password="pw-12345678", first_name="Wanjiku")
        self.client.force_login(u)
        self.client.post("/sacco/join/", {"pin": "4826", "pin2": "4826", "agree": "1"})
        loc = self.client.post("/sacco/save/", {"amount": "500"})["Location"]
        self.assertTrue(loc.startswith("/pay/?amount=500&ref=SAVE-"))
        ref = loc.split("ref=")[1]
        with mock.patch("pay.mpesa.stk_push", return_value={"ok": True, "checkout_request_id": "ws_1"}) as push:
            r = self.client.post(loc, {"phone": "0722000111", "amount": "500", "ref": ref})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(push.call_args[0][:2], ("254722000111", 500))
        self.assertContains(self.client.get("/sacco/save/"), "Waiting for M-Pesa")
        qp = Payment.objects.get(reference=ref)
        qp.status = "PAID"
        qp.save()
        after_paid(qp)                          # paid found by the status check, before the callback
        qp.receipt = "QSAVE1"
        qp.save()
        after_paid(qp)                          # the callback arrives later with the receipt
        m = Member.objects.get(user=u)
        self.assertEqual(services.standing(m)["savings"], 500)
        self.assertEqual(m.entries.get().receipt, "QSAVE1")
        self.assertContains(self.client.get("/sacco/save/"), "✓ Saved · QSAVE1")
