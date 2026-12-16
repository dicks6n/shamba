"""Safaricom Daraja STK push (Lipa na M-Pesa Online), for a till or a paybill."""
import base64
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from django.conf import settings

logger = logging.getLogger("pay")


def format_phone(phone):
    """Any Kenyan format -> 2547XXXXXXXX / 2541XXXXXXXX. Returns '' if invalid."""
    digits = "".join(filter(str.isdigit, phone or ""))
    if digits.startswith("254"):
        digits = digits[3:]
    elif digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 9 and digits[0] in "71":
        return f"254{digits}"
    return ""


def _token():
    key, secret = settings.MPESA_CONSUMER_KEY, settings.MPESA_CONSUMER_SECRET
    if not key or not secret:
        raise RuntimeError("M-Pesa keys are not set (MPESA_CONSUMER_KEY / MPESA_CONSUMER_SECRET).")
    auth = base64.b64encode(f"{key}:{secret}".encode()).decode()
    r = requests.get(f"{settings.MPESA_BASE_URL}/oauth/v1/generate?grant_type=client_credentials",
                     headers={"Authorization": f"Basic {auth}"}, timeout=30)
    if r.status_code != 200:
        raise MpesaError(f"M-Pesa login failed (HTTP {r.status_code}). Check the Daraja consumer key and secret, "
                         "and that the app is live (production) for this store number.", r.text[:300])
    try:
        return r.json()["access_token"]
    except (ValueError, KeyError):
        raise MpesaError("M-Pesa login gave an unexpected answer.", r.text[:300])


class MpesaError(Exception):
    """A problem worth showing: the first argument is safe for customers, the second is detail for the logs."""


def explain(exc):
    """A short, safe reason for a failed request."""
    if isinstance(exc, MpesaError):
        return exc.args[0]
    if isinstance(exc, RuntimeError):
        return str(exc)
    if isinstance(exc, (requests.exceptions.ProxyError, requests.exceptions.ConnectionError)):
        return ("The server can't reach Safaricom. On a free PythonAnywhere account only allowed sites can be "
                "reached; upgrade the account.")
    if isinstance(exc, requests.exceptions.Timeout):
        return "Safaricom took too long to answer. Please try again."
    return "Could not reach M-Pesa. Please try again."


def _password():
    ts = datetime.now(ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d%H%M%S")  # Daraja expects Kenyan time
    raw = f"{settings.MPESA_SHORTCODE}{settings.MPESA_PASSKEY}{ts}"
    return base64.b64encode(raw.encode()).decode(), ts


def callback_url():
    url = settings.MPESA_CALLBACK_URL
    if settings.MPESA_CALLBACK_TOKEN:
        url += ("&" if "?" in url else "?") + "t=" + settings.MPESA_CALLBACK_TOKEN
    return url


def stk_push(phone, amount, reference, description):
    """Returns {'ok': True, 'checkout_request_id', 'merchant_request_id'} or {'ok': False, 'error'}."""
    try:
        password, ts = _password()
        payload = {
            "BusinessShortCode": settings.MPESA_SHORTCODE,
            "Password": password,
            "Timestamp": ts,
            "TransactionType": settings.MPESA_TRANSACTION_TYPE,
            "Amount": max(1, int(round(amount))),
            "PartyA": phone,
            "PartyB": settings.MPESA_PARTY_B or settings.MPESA_SHORTCODE,
            "PhoneNumber": phone,
            "CallBackURL": callback_url(),
            "AccountReference": reference[:12],
            "TransactionDesc": description[:13],
        }
        r = requests.post(f"{settings.MPESA_BASE_URL}/mpesa/stkpush/v1/processrequest", json=payload,
                          headers={"Authorization": f"Bearer {_token()}"}, timeout=30)
        try:
            data = r.json()
        except ValueError:
            raise MpesaError(f"M-Pesa gave an unexpected answer (HTTP {r.status_code}).", r.text[:300])
        if r.status_code == 200 and str(data.get("ResponseCode")) == "0":
            return {"ok": True, "checkout_request_id": data["CheckoutRequestID"],
                    "merchant_request_id": data.get("MerchantRequestID", "")}
        logger.warning("STK push refused: %s", data)
        msg = data.get("errorMessage") or data.get("ResponseDescription") or "M-Pesa refused the request."
        code = str(data.get("errorCode", ""))
        hint = {"400.002.02": " Check the store number, till and passkey settings.",
                "404.001.03": " The Daraja app or passkey does not match this store number.",
                "500.001.1001": " The passkey or store number is wrong, or the app is not live yet."}.get(code, "")
        if "callback" in msg.lower():
            hint = " SITE_URL in the .env file must be your https:// address."
        return {"ok": False, "error": f"M-Pesa: {msg}.{hint}".replace("..", "."), "detail": data}
    except Exception as exc:  # network, settings, bad JSON
        logger.exception("STK push failed")
        return {"ok": False, "error": explain(exc), "detail": getattr(exc, "args", [""])[-1]}


def stk_query(checkout_request_id):
    """Returns {'status': 'paid'|'pending'|'failed', 'desc': str}."""
    try:
        password, ts = _password()
        r = requests.post(f"{settings.MPESA_BASE_URL}/mpesa/stkpushquery/v1/query",
                          json={"BusinessShortCode": settings.MPESA_SHORTCODE, "Password": password,
                                "Timestamp": ts, "CheckoutRequestID": checkout_request_id},
                          headers={"Authorization": f"Bearer {_token()}"}, timeout=30)
        data = r.json()
        code = str(data.get("ResultCode", ""))
        if code == "0":
            return {"status": "paid", "desc": data.get("ResultDesc", "")}
        if code in ("", "1037") or "processed" in str(data.get("errorMessage", "")).lower():
            return {"status": "pending", "desc": data.get("ResultDesc", "Waiting for PIN")}
        return {"status": "failed", "desc": data.get("ResultDesc", "Payment failed")}
    except Exception:
        logger.exception("STK query failed")
        return {"status": "pending", "desc": "Still checking..."}
