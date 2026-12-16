"""Enter or replace the Daraja keys in ~/shamba/.env (typing is hidden; nothing is printed)."""
from getpass import getpass
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Enter the Daraja consumer key, consumer secret and passkey again"

    def handle(self, **opts):
        path = Path(settings.BASE_DIR) / ".env"
        lines = path.read_text().splitlines() if path.exists() else []
        self.stdout.write("Copy each value from developer.safaricom.co.ke (your app for store 4701129). "
                          "Press Enter to keep the current one.")
        new = {}
        for key, label in (("MPESA_CONSUMER_KEY", "Consumer key"), ("MPESA_CONSUMER_SECRET", "Consumer secret"),
                           ("MPESA_PASSKEY", "Passkey (Lipa na M-Pesa Online)")):
            v = getpass(f"  {label}: ").strip()
            if v:
                new[key] = v
        site = input("  Your site address [https://assetyangu.pythonanywhere.com]: ").strip()
        new["SITE_URL"] = (site or "https://assetyangu.pythonanywhere.com").rstrip("/")
        new.setdefault("MPESA_ENVIRONMENT", "production")
        out, seen = [], set()
        for ln in lines:
            k = ln.split("=", 1)[0].strip()
            if k in new:
                out.append(f"{k}={new[k]}")
                seen.add(k)
            else:
                out.append(ln)
        out += [f"{k}={v}" for k, v in new.items() if k not in seen]
        path.write_text("\n".join(out) + "\n")
        path.chmod(0o600)
        self.stdout.write(self.style.SUCCESS("Saved. Now reload the web app (Web tab → Reload) and run: "
                                             "python manage.py mpesa_check"))
