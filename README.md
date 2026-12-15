# Shamba Yetu Lands

A one-page site for selling and leasing land in Kenya, with farm produce,
shared lorries and team checks. It runs as a claude.ai artifact:
https://claude.ai/artifact/3tqHmajgxqF4vPYPqrXbaU

## Files

| Path | What it is |
|---|---|
| `index.html` | The whole site: page, styles and script |
| `locations.json` | All 47 counties, their constituencies and wards, plus towns and trading centres |
| `photos/` | Sample listing photos from Wikimedia Commons (credits below) |
| `data/` | Sample listings and produce the tests load |
| `tests/` | Playwright smoke tests that take screenshots |
| `pay/`, `site_config/`, `manage.py` | The M-Pesa pay page (Django), hosted on PythonAnywhere |
| `deploy/pythonanywhere.sh` | Sets up or updates the pay page on PythonAnywhere |

## What the site does

- Land for sale or lease, with search by county, constituency and ward.
- Sellers and farmers submit by WhatsApp with a `SYL1.` code. The team
  imports the code, and the post stays pending until the team approves it.
- After a set number of free posts, a posting plan must be paid for
  (Starter, Business, Unlimited).
- Paid site viewings. Payment goes to the Delight Care Plus M-Pesa till.
  The "Pay now" button uses the payment link in Business details, for
  example `https://delightcareplus.com/pay/?amount={amount}&ref={ref}`.
- Land checks: a 4-step document checklist and seller KYC.
- Farm produce with shared lorries, drop-off stages and buyer tiers.
- Basket ordering for supermarkets, schools, institutions and big traders,
  with gate delivery or stage pickup.
- Lorry owners can register to deliver; the team approves them.
- A team desk, shown only to editors, for approvals, visits, orders and lorries.

## Where data lives

Listings, orders, photos and settings are saved in the artifact's own storage
(`window.claude`), which only exists on claude.ai. So the land site runs only
there. The copy of `index.html` in this repo is for safekeeping: opened
anywhere else it shows no listings and saves nothing.

## Pay page (`/pay/`)

The land site's **Pay now** button opens
`https://<host>/pay/?amount=1000&ref=VISIT-S034`. The customer enters their
number and gets an M-Pesa prompt from **Delight Care Plus, Till 4977609**.
Once they enter their PIN, the page shows the M-Pesa code. The team sees every
payment at `/admin/`.

- The prompt is a Buy Goods payment: store number 4701129 is the shortcode and
  Till 4977609 receives the money (`MPESA_SHORTCODE`, `MPESA_PARTY_B`).
- Only the amounts in `PAY_AMOUNTS` are accepted (default `500,1000,1500,3000`).
- Safaricom's callback goes to `/pay/callback/?t=<MPESA_CALLBACK_TOKEN>`;
  calls without the token are refused.
- Limits: 3 prompts per phone every 10 minutes, 10 per visitor every hour.
- `/` sends visitors to the land site on claude.ai.

### Put it on PythonAnywhere

1. On the **Web** tab: *Add a new web app* > *Next* > *Manual configuration* >
   *Python 3.10* > *Next*.
2. Open a **Bash console** and run:

   ```bash
   git clone https://github.com/dicks6n/shamba.git ~/shamba && bash ~/shamba/deploy/pythonanywhere.sh
   ```

   It asks for the Daraja consumer key, consumer secret and passkey for store
   number 4701129, then for a team login for `/admin/`.
3. Back on the **Web** tab, set *Virtualenv* to `/home/<you>/.virtualenvs/shamba`,
   add a static files entry `/static/` -> `/home/<you>/shamba/staticfiles`,
   turn on *Force HTTPS*, and press **Reload**.
4. In the land site's Business details, set the payment link to
   `https://<you>.pythonanywhere.com/pay/?amount={amount}&ref={ref}`.

To update later, run `bash ~/shamba/deploy/pythonanywhere.sh` again.

Free PythonAnywhere accounts can only reach an allowed list of sites. The
script checks whether `api.safaricom.co.ke` is reachable and says so.

## Run locally

The pay page:

```bash
pip install -r requirements.txt && python manage.py migrate && python manage.py runserver
```

Then open http://127.0.0.1:8000/pay/?amount=1000&ref=TEST. Run its tests with `python manage.py test pay`.

The smoke tests serve the land page with `python3 -m http.server 8765`.

## Tests

The tests need Node and Playwright. Start the local server first, then run:

```bash
mkdir -p shots && node tests/shot5.js
```

Set `SITE` to test another address and `OUT` to change the screenshot folder.

## Photo credits

| File | Source | Author | Licence |
|---|---|---|---|
| `kitengela.jpg` | [Kitengela plains, view towards Nairobi.jpg](https://commons.wikimedia.org/wiki/File:Kitengela_plains,_view_towards_Nairobi.jpg) | Rotsee | CC BY-SA 4.0 |
| `kajiado1.jpg` | [Kajiado 2017 01.jpg](https://commons.wikimedia.org/wiki/File:Kajiado_2017_01.jpg) | flightlog | CC BY 2.0 |
| `kajiado5.jpg` | [Kajiado 2017 05.jpg](https://commons.wikimedia.org/wiki/File:Kajiado_2017_05.jpg) | flightlog | CC BY 2.0 |
| `kiambutea.jpg` | [Tea Plantation in Kiambu County in Kenya.jpg](https://commons.wikimedia.org/wiki/File:Tea_Plantation_in_Kiambu_County_in_Kenya.jpg) | Cmwaura | CC BY-SA 4.0 |
| `teacc0.jpg` | [Tea Farm in Kenya.jpg](https://commons.wikimedia.org/wiki/File:Tea_Farm_in_Kenya.jpg) | SeanTwice | CC0 |
| `mtkmaize.jpg` | [Maize on a Mount Kenya farm.jpg](https://commons.wikimedia.org/wiki/File:Maize_on_a_Mount_Kenya_farm.jpg) | CIAT | CC BY-SA 2.0 |
| `maizebeans.jpg` | [Maize and beans farm.jpg](https://commons.wikimedia.org/wiki/File:Maize_and_beans_farm.jpg) | Cut angles | CC BY-SA 4.0 |
| `maimahiu.jpg` | [Kenya 2013. The road Naivasha-Nairobi near Mai Mahiu - panoramio.jpg](https://commons.wikimedia.org/wiki/File:Kenya_2013._The_road_Naivasha-Nairobi_near_Mai_Mahiu_-_panoramio.jpg) | Roma Neus | CC BY 3.0 |
| `diani.jpg` | [Diani Beach overlooking the Indian Ocean.jpg](https://commons.wikimedia.org/wiki/File:Diani_Beach_overlooking_the_Indian_Ocean.jpg) | JLukorito | CC BY-SA 4.0 |
| `machakos.jpg` | [Plain view.jpg](https://commons.wikimedia.org/wiki/File:Plain_view.jpg) | Consolata Ndunda | CC BY-SA 4.0 |
| `mara.jpg` | [Savanna landscape with trees, Northern Mara, Kenya.jpg](https://commons.wikimedia.org/wiki/File:Savanna_landscape_with_trees,_Northern_Mara,_Kenya.jpg) | Daniel Case | CC BY-SA 4.0 |
| `tigoni.jpg` | [Tea Plantation in Tigoni, Kenya.jpg](https://commons.wikimedia.org/wiki/File:Tea_Plantation_in_Tigoni,_Kenya.jpg) | Cmwaura | CC BY-SA 4.0 |
