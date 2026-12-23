# Shamba Yetu Lands

A one-page site for selling and leasing land in Kenya, with farm produce,
shared lorries and team checks. It runs on PythonAnywhere (Django), with M-Pesa
payments to Till 4977609.

## Files

| Path | What it is |
|---|---|
| `index.html` | The whole site: page, styles and script |
| `locations.json` | All 47 counties, their constituencies and wards, plus towns and trading centres |
| `photos/` | Sample listing photos from Wikimedia Commons (credits below) |
| `data/` | Starting listings (`seed.json`) and the sample data the tests load |
| `tests/` | Playwright smoke tests that take screenshots |
| `store/` | The site's data store and the bridge script for the page |
| `members/` | Seller, farmer and buyer accounts at `/account/` |
| `materials/` | Building materials and quarry products at `/materials/` (ballast, hardcore, stones, sand, dust, murram, blocks, cement, steel, roofing) |
| `sacco/` | Sacco at `/sacco/`: M-Pesa savings, an automatic sales record, a loan score and limit, loans and repayments; team side at `/control/sacco/` |
| `control/` | The team control panel at `/control/` (`templates/control/base.html` and the pages that extend it) |
| `pay/`, `site_config/`, `manage.py` | The M-Pesa pay page and the Django project |
| `deploy/pythonanywhere.sh` | Sets up or updates the pay page on PythonAnywhere |

## What the site does

- Land for sale or lease, with search by county, constituency and ward.
- Sellers and farmers submit by WhatsApp with a `SYL1.` code. The team
  imports the code, and the post stays pending until the team approves it.
- After a set number of free posts, a posting plan must be paid for
  (Starter, Business, Unlimited).
- Paid site viewings. Payment goes to M-Pesa Till 4977609.
  The "Pay now" button uses the payment link in Business details, for
  example `https://delightcareplus.com/pay/?amount={amount}&ref={ref}`.
- Land checks: a 4-step document checklist and seller KYC.
- Farm produce with shared lorries, drop-off stages and buyer tiers.
- Basket ordering for supermarkets, schools, institutions and big traders,
  with gate delivery or stage pickup.
- Lorry owners can register to deliver; the team approves them.
- A team desk, shown only to editors, for approvals, visits, orders and lorries.

## Where it runs

The site runs on PythonAnywhere, at `https://<you>.pythonanywhere.com/`.
The page was first written as a claude.ai artifact, so it talks to its storage
through `window.claude`. On the server, `store/static/store/bridge.js` provides
that same small API, backed by the Django app in `store/`:

- Listings, produce, lorries, orders, transporters and the site details are
  stored as documents (`store.Doc`). Photos and the logo are stored as
  uploads (`store.Asset`) and served at `/_blob/<id>`.
- Everyone can read listings, produce and lorries. Posts still waiting for
  approval stay hidden. Orders and transporters are team-only.
- Only the team can post, edit, approve or upload. The team works in the
  control panel at `/control/` (`control/`), which looks like the site: land,
  produce, lorries, orders, site visits, transporters, M-Pesa payments,
  business details and team members. Once signed in, the land page also shows
  **Post** and the team desk.
- Sellers, farmers and buyers have accounts (`members/`, at `/account/`).
  They sign up and log in with their phone number:
  - sellers and farmers post land or produce with photos; posts wait for the
    team's approval (land after the four checks);
  - after the free posts (Business details, default 3), a posting plan is paid
    by M-Pesa (`SUB-<PLAN>-U<id>`) and lasts 30 days;
  - buyers book site visits and pay the fee by M-Pesa; the visit is confirmed
    as soon as Safaricom confirms the payment;
  - everyone sees their posts, visits, orders and M-Pesa payments.
  The team sees everyone under **Sellers and buyers** in the control panel and
  can reset passwords or block accounts.
- `python manage.py load_seed` loads the starting listings and photos from
  `data/seed.json` on an empty site, and sets the **Pay now** link to this
  server's `/pay/` page.

## Home page (`/`) and land page (`/land/`)

- `/` is the front page: a land search (county, buy or lease, town, verified only) on a big photo, six service boxes, checked land listings, how we check every plot, produce, building materials, the Sacco and selling, in simple English with Swahili. The search opens `/land/?county=…&kind=sale&q=…&verified=1`.
- The land and farm-produce page (index.html) is now at `/land/`.
- On phones every page has a bottom tab bar: Home, Find, Sell, Sacco, Me.

## Sacco (`/sacco/`)

- Banking: an account number (SY00001), available balance, Save (M-Pesa), Send to another member by account number or phone (free, instant, needs the 4-digit PIN), Withdraw to M-Pesa (the team sends it), and a statement for any dates that can be printed, saved as PDF or downloaded for Excel.
- Shamba Pay cards: up to 3 free virtual cards a member, with a lock switch, daily limit and card number shown only after the PIN. They spend the Sacco balance on this site (closed loop): they are not Visa or Mastercard cards. Building materials can be paid by card; when the team marks the order delivered the supplier's Sacco account is paid, and a cancelled order is refunded.

- Members join from their account and get a member number (SY00001…). A joining fee is optional (Business details).
- Savings: any amount from KES 10 through Pay now (`SAVE-` reference). It is recorded when M-Pesa confirms. Withdrawals are requests the team sends by M-Pesa and records.
- Sales record: plots marked sold or leased, delivered produce in basket orders, and delivered building-materials orders count automatically for the member who posted them. The team can add sales made off the site.
- Loan limit = savings × 3 + 25% of the last 6 months' sales, up to KES 500,000 (all set in Business details). Score 0–100 from savings, sales, saving every month, time as a member and loan history.
- The team approves, sends the money by M-Pesa and records the code. Members repay with Pay now (`LOAN-` reference), recorded on its own.
- Before taking members' money, register the Sacco with the Commissioner for Co-operative Development (and SASRA if it takes deposits). Lending to the public may also need a Central Bank of Kenya licence.

## Pay page (`/pay/`)

The land site's **Pay now** button opens
`https://<host>/pay/?amount=1000&ref=VISIT-S034`. The customer enters their
number and gets an M-Pesa prompt to pay **Till 4977609**. The page shows the "Pay to" name from Business details (or the business name).
Once they enter their PIN, the page shows the M-Pesa code. The team sees every
payment at `/admin/`.

- The prompt is a Buy Goods payment: store number 4701129 is the shortcode and
  Till 4977609 receives the money (`MPESA_SHORTCODE`, `MPESA_PARTY_B`).
- Only the amounts in `PAY_AMOUNTS` are accepted (default `500,1000,1500,3000`).
- Safaricom's callback goes to `/pay/callback/?t=<MPESA_CALLBACK_TOKEN>`;
  calls without the token are refused.
- Limits: 3 prompts per phone every 10 minutes, 10 per visitor every hour.

### Put it on PythonAnywhere

1. On the **Web** tab: *Add a new web app* > *Next* > *Manual configuration* >
   *Python 3.10* > *Next*.
2. Open a **Bash console** and run:

   ```bash
   git clone https://github.com/dicks6n/shamba.git ~/shamba && bash ~/shamba/deploy/pythonanywhere.sh
   ```

   It asks for the Daraja consumer key, consumer secret and passkey for store
   number 4701129, then for a team login.
3. Back on the **Web** tab, set *Virtualenv* to `/home/<you>/.virtualenvs/shamba`,
   add a static files entry `/static/` -> `/home/<you>/shamba/staticfiles`,
   turn on *Force HTTPS*, and press **Reload**.
4. Open `https://<you>.pythonanywhere.com/`. The **Pay now** link is already
   set to this server.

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

## Simple pages (one job each)

Easy pages with big text and buttons, step-by-step forms, English with Swahili, a help bar
(call or WhatsApp the business number set in /control/site/) and an "A+ Bigger text" button.
No account is needed to order: a name and phone number are enough.

| Page | What it does |
|---|---|
| `/land/` and `/land/<id>/` | Find land to buy or lease, see the four checks, book a visit |
| `/produce/` and `/produce/<id>/` | Order farm produce (saved as a basket order for the team) |
| `/lorries/` and `/lorries/<id>/` | Join a shared lorry; the price drops as you buy more |
| `/transport/` | Lorry, canter and pickup owners register to carry loads |
| `/explore/` | The old all-in-one page with the map and every filter |

Start a lorry (`/lorries/start/`): a buyer picks produce a farmer has posted and a checked
(approved) lorry. The lorry stays hidden until its owner accepts at `/lorries/<id>/owner/`, setting
how much it carries, the transport charge per unit and the day. Then others can join. The owner
confirms buyers, then presses Start loading, On the road and Delivered. Owners log in with the
phone they registered and find their jobs at `/lorries/mine/`. The team can open any lorry's owner
page from /control/lorries/ and send the owner a private link on WhatsApp.

When the team confirms a lorry buyer in /control/orders/, the lorry's "units taken" updates by itself.
Old links such as `/land/#l-<id>` still open the right page.

## Orders: track and pay

Every produce and lorry order gets a 6-character order number and its own page at `/orders/<id>/`
showing five steps: sent, confirmed, paid, on the way, delivered. Buyers find it again at `/orders/`
with the order number and their phone (or see all their orders there when logged in). Once the team or
the lorry owner confirms an order, a "Pay with M-Pesa" button appears (reference `ORD-<id>`, amount
fixed to the order total). When M-Pesa confirms, the order is marked paid and the lorry count updates.

Sample data: 10 checked lorries with Kenyan plates (`smptruck01`-`10`) and two sample loads
(`smpload01` loading, `smpload02` on the road). Delete them in /control/ when real ones exist.

## Near me: farmers, lorries and exact locations

- Every form that needs a place (posting land, harvest or materials, registering a lorry, a farm
  profile, a lorry trip) has a location picker: "Use my location now" keeps the phone's GPS reading
  until it is within about 10 m, and the pin can be dragged on a satellite map to the exact spot.
  Search uses OpenStreetMap; map tiles come from Esri (satellite) and OpenStreetMap (streets).
  Leaflet is served from `market/vendor/` by `/map/<file>`, so no static-files setup is needed.
- `/near/` lists farmers, empty and incoming lorries, checked lorries, produce and land within
  5 to 200 km of the visitor (GPS or county centre), on a map.
- Farmers join at `/near/me/`. Their exact spot is never shown: distance is measured from a point
  rounded to about 500 m, and phone numbers show to logged-in members only.
- Lorry owners post trips at `/lorries/trip/new/` (empty lorry looking for a load, or lorry with
  space on the way), mostly to and from Nairobi and Mombasa markets, and tap "My lorry is here now"
  at `/lorries/mine/`.
- Land pages show the pin on a satellite map with a Get directions button.
