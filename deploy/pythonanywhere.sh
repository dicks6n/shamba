#!/usr/bin/env bash
# Set up (or update) Shamba Yetu Lands on PythonAnywhere: the land site and its M-Pesa pay page.
#
# First time, in a PythonAnywhere Bash console:
#   git clone https://github.com/dicks6n/shamba.git ~/shamba && bash ~/shamba/deploy/pythonanywhere.sh
# Later updates:
#   bash ~/shamba/deploy/pythonanywhere.sh
#
# It asks for your Daraja keys once and keeps them in ~/shamba/.env (never printed, never in git).
set -euo pipefail

APP="$HOME/shamba"
VENV="$HOME/.virtualenvs/shamba"
PY="${PY:-python3.10}"
HOST="${HOST:-$USER.pythonanywhere.com}"
WSGI="/var/www/$(echo "$HOST" | tr '.' '_')_wsgi.py"

cd "$APP"
echo "1/6  Getting the latest code"
git pull --ff-only origin main

echo "2/6  Python packages"
[ -x "$VENV/bin/python" ] || "$PY" -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q -r requirements.txt

echo "3/6  Settings (.env)"
if [ ! -f .env ]; then
    echo "     Enter the Daraja keys for store number 4701129 (typing is hidden)."
    read -rsp "     Consumer key: " CK; echo
    read -rsp "     Consumer secret: " CS; echo
    read -rsp "     Passkey (Lipa na M-Pesa Online): " PK; echo
    umask 077
    cat > .env <<ENV
DEBUG=False
SECRET_KEY=$("$VENV/bin/python" -c 'import secrets; print(secrets.token_urlsafe(50))')
ALLOWED_HOSTS=$HOST
SITE_URL=https://$HOST
MPESA_ENVIRONMENT=production
MPESA_CONSUMER_KEY=$CK
MPESA_CONSUMER_SECRET=$CS
MPESA_PASSKEY=$PK
MPESA_SHORTCODE=4701129
MPESA_PARTY_B=4977609
MPESA_TRANSACTION_TYPE=CustomerBuyGoodsOnline
MPESA_CALLBACK_TOKEN=$("$VENV/bin/python" -c 'import secrets; print(secrets.token_urlsafe(24))')
PAY_AMOUNTS=500,1000,1500,3000
ENV
    unset CK CS PK
    echo "     Saved to $APP/.env"
else
    echo "     Keeping the existing .env"
fi

echo "4/6  Database, listings and photos"
"$VENV/bin/python" manage.py migrate --noinput -v0
"$VENV/bin/python" manage.py load_seed
"$VENV/bin/python" manage.py collectstatic --noinput -v0
"$VENV/bin/python" manage.py check --deploy 2>/dev/null | tail -1 || true

echo "5/6  Can this account reach Safaricom? (full check: python manage.py mpesa_check)"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 https://api.safaricom.co.ke/oauth/v1/generate || true)
if [ "$code" = "000" ] || [ "$code" = "403" ]; then
    echo "     NO: api.safaricom.co.ke is blocked (HTTP $code). Free accounts only reach allowed sites:"
    echo "     upgrade the account (Account page), then run this again. Payments cannot work until then."
else
    echo "     Yes (Safaricom answered with HTTP $code)"
fi

echo "6/6  Web app"
if [ -f "$WSGI" ]; then
    cat > "$WSGI" <<PYEOF
import os
import sys

path = "$APP"
if path not in sys.path:
    sys.path.insert(0, path)
os.environ["DJANGO_SETTINGS_MODULE"] = "site_config.settings"

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
PYEOF
    touch "$WSGI"
    echo "     WSGI file written and the site reloaded."
else
    echo "     No web app yet. On the Web tab: Add a new web app > Next > Manual configuration > Python 3.10,"
    echo "     then run this script again."
fi

if ! "$VENV/bin/python" manage.py shell -c "from django.contrib.auth import get_user_model as g; raise SystemExit(0 if g().objects.filter(is_superuser=True).exists() else 1)"; then
    echo
    echo "Create the team login for the control panel (https://$HOST/control/):"
    "$VENV/bin/python" manage.py createsuperuser
fi

cat <<DONE

Done. On the Web tab, check once:
  Virtualenv:    $VENV
  Static files:  URL /static/  ->  Directory $APP/staticfiles
  Force HTTPS:   on
Then press Reload.

Your site:     https://$HOST/
Control panel: https://$HOST/control/
Accounts:      https://$HOST/account/   (sellers and buyers sign up here)
Materials:     https://$HOST/materials/ (quarry products and building materials)
Sacco:         https://$HOST/sacco/     (savings and loans; team side at /control/sacco/)
Pay page test: https://$HOST/pay/?amount=1000&ref=TEST
DONE
