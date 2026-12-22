import json
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Payment
from .views import _key


@override_settings(PAY_AMOUNTS={1000, 1500}, MPESA_CALLBACK_TOKEN="")
class QuickPayTests(TestCase):
    url = "/pay/"

    def test_form_shows_amount_and_purpose(self):
        r = self.client.get(self.url, {"amount": "1000", "ref": "VISIT-S034-AB12C"})
        self.assertContains(r, "KES 1,000")
        self.assertContains(r, "Site viewing fee")

    def test_amount_not_on_list_is_refused(self):
        r = self.client.get(self.url, {"amount": "7", "ref": "VISIT-X"})
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "not valid", status_code=400)

    def test_reference_is_cleaned(self):
        r = self.client.get(self.url, {"amount": "1000", "ref": "<script>visit-1"})
        self.assertContains(r, "SCRIPTVISIT-1")
        self.assertNotContains(r, "<script>visit")

    @mock.patch("pay.mpesa.stk_push", return_value={"ok": True, "checkout_request_id": "ws_CO_1", "merchant_request_id": "m"})
    def test_prompt_sent_and_callback_records_receipt(self, push):
        r = self.client.post(self.url, {"amount": "1000", "ref": "VISIT-S034", "phone": "0712345678"})
        qp = Payment.objects.get()
        self.assertRedirects(r, reverse("pay:wait", args=[qp.pk, _key(qp.pk)]), fetch_redirect_response=False)
        push.assert_called_once_with("254712345678", 1000, f"LND{qp.pk}", "Land site fee")
        body = {"Body": {"stkCallback": {"CheckoutRequestID": "ws_CO_1", "ResultCode": 0, "CallbackMetadata": {"Item": [
            {"Name": "Amount", "Value": 1000}, {"Name": "MpesaReceiptNumber", "Value": "SLK4ABC123"}]}}}}
        self.client.post("/pay/callback/", json.dumps(body), content_type="application/json")
        qp.refresh_from_db()
        self.assertEqual((qp.status, qp.receipt), ("PAID", "SLK4ABC123"))
        d = self.client.get(reverse("pay:status", args=[qp.pk, _key(qp.pk)])).json()
        self.assertEqual(d, {"status": "paid", "receipt": "SLK4ABC123", "message": ""})

    @mock.patch("pay.mpesa.stk_push", return_value={"ok": True, "checkout_request_id": "ws_CO_2", "merchant_request_id": "m"})
    def test_underpayment_is_not_marked_paid(self, push):
        self.client.post(self.url, {"amount": "1500", "ref": "SUB-BUSINESS", "phone": "0712345678"})
        body = {"Body": {"stkCallback": {"CheckoutRequestID": "ws_CO_2", "ResultCode": 0, "CallbackMetadata": {"Item": [
            {"Name": "Amount", "Value": 10}, {"Name": "MpesaReceiptNumber", "Value": "SLK4ABC999"}]}}}}
        self.client.post("/pay/callback/", json.dumps(body), content_type="application/json")
        self.assertEqual(Payment.objects.get().status, "FAILED")

    @mock.patch("pay.mpesa.stk_push", return_value={"ok": True, "checkout_request_id": "x", "merchant_request_id": "m"})
    def test_phone_rate_limit(self, push):
        for i in range(5):
            self.client.post(self.url, {"amount": "1000", "ref": f"VISIT-{i}", "phone": "0712345678"})
        r = self.client.post(self.url, {"amount": "1000", "ref": "VISIT-9", "phone": "0712345678"})
        self.assertEqual(r.status_code, 429)
        self.assertContains(r, "wait 10 minutes", status_code=429)
        self.assertEqual(push.call_count, 5)

    @mock.patch("pay.mpesa.stk_push", return_value={"ok": True, "checkout_request_id": "x", "merchant_request_id": "m"})
    def test_pressing_twice_reuses_the_waiting_prompt(self, push):
        a = self.client.post(self.url, {"amount": "1000", "ref": "VISIT-1", "phone": "0712345678"})
        b = self.client.post(self.url, {"amount": "1000", "ref": "VISIT-1", "phone": "0712345678"})
        self.assertEqual(a["Location"], b["Location"])
        self.assertEqual(push.call_count, 1)

    @mock.patch("pay.mpesa.stk_push", return_value={"ok": False, "error": "M-Pesa is busy."})
    def test_failed_sends_do_not_lock_the_phone(self, push):
        for _ in range(6):
            r = self.client.post(self.url, {"amount": "1000", "ref": "VISIT-1", "phone": "0712345678"})
        self.assertEqual(r.status_code, 502)
        self.assertEqual(push.call_count, 6)

    def test_wait_page_needs_the_right_key(self):
        qp = Payment.objects.create(reference="VISIT-1", amount=1000, phone="254712345678")
        self.assertEqual(self.client.get(f"/pay/{qp.pk}/wrongkey/").status_code, 404)
        self.assertEqual(self.client.get(reverse("pay:wait", args=[qp.pk, _key(qp.pk)])).status_code, 200)

    def test_unknown_callback_is_accepted(self):
        body = {"Body": {"stkCallback": {"CheckoutRequestID": "nope", "ResultCode": 0}}}
        r = self.client.post("/pay/callback/", json.dumps(body), content_type="application/json")
        self.assertEqual(r.json()["ResultCode"], 0)


class TillDefaultsTests(TestCase):
    """The STK push pays Till 4977609: store number as shortcode, till as PartyB, Buy Goods."""

    @mock.patch("pay.mpesa._token", return_value="tok")
    @mock.patch("pay.mpesa.requests.post")
    def test_stk_push_goes_to_till(self, post, _tok):
        from django.conf import settings
        from pay import mpesa

        post.return_value.json.return_value = {"ResponseCode": "0", "CheckoutRequestID": "ws_CO_9", "MerchantRequestID": "m"}
        post.return_value.status_code = 200
        mpesa.stk_push("0712345678", 1000, "LND1", "Land site fee")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["PartyB"], settings.MPESA_PARTY_B)
        self.assertEqual(body["TransactionType"], settings.MPESA_TRANSACTION_TYPE)
        if not __import__("os").environ.get("MPESA_PARTY_B"):
            self.assertEqual(body["BusinessShortCode"], "4701129")
            self.assertEqual(body["PartyB"], "4977609")
            self.assertEqual(body["TransactionType"], "CustomerBuyGoodsOnline")


@override_settings(MPESA_CALLBACK_TOKEN="s3cret")
class CallbackTokenTests(TestCase):
    def test_callback_without_token_is_refused(self):
        qp = Payment.objects.create(reference="VISIT-1", amount=1000, phone="254712345678", checkout_request_id="ws_CO_7")
        body = {"Body": {"stkCallback": {"CheckoutRequestID": "ws_CO_7", "ResultCode": 0, "CallbackMetadata": {"Item": [
            {"Name": "Amount", "Value": 1000}, {"Name": "MpesaReceiptNumber", "Value": "FAKE000000"}]}}}}
        r = self.client.post("/pay/callback/", json.dumps(body), content_type="application/json")
        self.assertEqual(r.status_code, 403)
        qp.refresh_from_db()
        self.assertEqual(qp.status, "PENDING")
        self.client.post("/pay/callback/?t=s3cret", json.dumps(body), content_type="application/json")
        qp.refresh_from_db()
        self.assertEqual((qp.status, qp.receipt), ("PAID", "FAKE000000"))


class PayeeNameTests(TestCase):
    def test_pay_to_name_comes_from_business_details(self):
        from store.models import Doc
        url = "/pay/?amount=1000&ref=VISIT-1"
        r = self.client.get(url)
        self.assertContains(r, "Shamba Yetu Lands")
        self.assertNotContains(r, "Delight Care Plus")
        Doc.objects.create(coll="site", key="info", data={"name": "Shamba Yetu Lands", "tillName": "Asset Yangu Ltd"})
        r = self.client.get(url)
        self.assertContains(r, "Lipa na M-Pesa · Asset Yangu Ltd")
        self.assertContains(r, "<dd>Asset Yangu Ltd</dd>", html=False)
