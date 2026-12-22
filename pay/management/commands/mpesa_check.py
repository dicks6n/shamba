"""Find out why M-Pesa payments fail. Prints no secrets.

    python manage.py mpesa_check                 # settings, network and keys
    python manage.py mpesa_check --phone 0712345678   # also send a KES 1 prompt to that phone
"""
import os

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from pay import mpesa
from pay.models import Payment


def mask(v):
    return f"set ({len(v)} characters, ends …{v[-3:]})" if v else "MISSING"


class Command(BaseCommand):
    help = "Check the M-Pesa settings, Safaricom connection and Daraja keys"

    def add_arguments(self, parser):
        parser.add_argument("--phone", help="Send a KES 1 test prompt to this phone")

    def ok(self, msg):
        self.stdout.write(self.style.SUCCESS("  OK   ") + msg)

    def bad(self, msg):
        self.stdout.write(self.style.ERROR("  FIX  ") + msg)
        self.problems += 1

    def handle(self, phone=None, **opts):
        self.problems = 0
        s = settings
        self.stdout.write("\n1. Settings (from ~/shamba/.env)")
        self.stdout.write(f"     Environment:     {s.MPESA_ENVIRONMENT}  ({s.MPESA_BASE_URL})")
        self.stdout.write(f"     Store number:    {s.MPESA_SHORTCODE}   Till (PartyB): {s.MPESA_PARTY_B}")
        self.stdout.write(f"     Type:            {s.MPESA_TRANSACTION_TYPE}")
        self.stdout.write(f"     Consumer key:    {mask(s.MPESA_CONSUMER_KEY)}")
        self.stdout.write(f"     Consumer secret: {mask(s.MPESA_CONSUMER_SECRET)}")
        self.stdout.write(f"     Passkey:         {mask(s.MPESA_PASSKEY)}")
        cb = mpesa.callback_url().split("?")[0]
        self.stdout.write(f"     Callback URL:    {cb}")
        for name, v in (("consumer key", s.MPESA_CONSUMER_KEY), ("consumer secret", s.MPESA_CONSUMER_SECRET),
                        ("passkey", s.MPESA_PASSKEY)):
            if not v:
                self.bad(f"The {name} is missing. Run: python manage.py mpesa_keys")
            elif v != v.strip() or " " in v:
                self.bad(f"The {name} has spaces in it. Run: python manage.py mpesa_keys")
        if not cb.startswith("https://") or "127.0.0.1" in cb or "localhost" in cb:
            self.bad("The callback URL must be your public https:// address. Set SITE_URL=https://"
                     f"{os.environ.get('USER', 'yourname')}.pythonanywhere.com in .env")
        if s.MPESA_ENVIRONMENT != "production":
            self.bad("MPESA_ENVIRONMENT is not production, so real phones get no prompt.")
        if s.MPESA_TRANSACTION_TYPE == "CustomerBuyGoodsOnline" and s.MPESA_PARTY_B == s.MPESA_SHORTCODE:
            self.bad("For a till, PartyB must be the till number and the store number goes in MPESA_SHORTCODE.")

        self.stdout.write("\n2. Can the server reach Safaricom?")
        proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY") or "none"
        self.stdout.write(f"     Proxy: {proxy}")
        try:
            r = requests.get(f"{s.MPESA_BASE_URL}/oauth/v1/generate?grant_type=client_credentials", timeout=20)
            self.ok(f"Safaricom answered (HTTP {r.status_code}).")
        except requests.exceptions.RequestException as e:
            self.bad("Can't reach Safaricom: " + type(e).__name__ + ". On a free PythonAnywhere account only "
                     "allowed sites work. Upgrade the account (Account page, any paid plan), then reload.")
            self._end()
            return

        self.stdout.write("\n3. Do the Daraja keys work?")
        try:
            tok = mpesa._token()
            self.ok(f"Logged in to Daraja (token {len(tok)} characters).")
        except Exception as e:
            self.bad(mpesa.explain(e))
            if getattr(e, "args", None) and len(e.args) > 1:
                self.stdout.write(f"     Safaricom said: {e.args[1]}")
            self._end()
            return

        self.stdout.write("\n4. Recent payments")
        for p in Payment.objects.all()[:6]:
            self.stdout.write(f"     {p.created:%d %b %H:%M}  {p.reference}  {p.phone}  KES {p.amount}  {p.status}  {p.receipt or p.result_desc[:90]}")

        if phone:
            ph = mpesa.format_phone(phone)
            self.stdout.write(f"\n5. Sending a KES 1 prompt to {ph or phone}")
            if not ph:
                self.bad("That phone number is not valid.")
            else:
                res = mpesa.stk_push(ph, 1, "TEST", "Test")
                if res["ok"]:
                    self.ok("Safaricom accepted it. Check the phone for the PIN prompt. "
                            f"(CheckoutRequestID {res['checkout_request_id']})")
                else:
                    self.bad(res["error"])
                    self.stdout.write(f"     Safaricom said: {res.get('detail')}")
        else:
            self.stdout.write("\n5. To send yourself a KES 1 prompt: python manage.py mpesa_check --phone 07XXXXXXXX")
        self._end()

    def _end(self):
        if self.problems:
            self.stdout.write(self.style.ERROR(f"\n{self.problems} thing(s) to fix above.\n"))
        else:
            self.stdout.write(self.style.SUCCESS("\nNo problems found.\n"))
