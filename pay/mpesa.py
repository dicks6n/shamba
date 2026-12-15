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
    r.raise_for_status()
    return r.json()["access_token"]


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
        data = r.json()
        if r.status_code == 200 and str(data.get("ResponseCode")) == "0":
            return {"ok": True, "checkout_request_id": data["CheckoutRequestID"],
                    "merchant_request_id": data.get("MerchantRequestID", "")}
        logger.warning("STK push refused: %s", data)
        return {"ok": False, "error": data.get("errorMessage") or data.get("ResponseDescription")
                or "M-Pesa refused the request."}
    except Exception as exc:  # network, settings, bad JSON
        logger.exception("STK push failed")
        return {"ok": False, "error": str(exc) if settings.DEBUG else "Could not reach M-Pesa. Please try again."}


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
