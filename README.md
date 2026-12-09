# Frieden Proxy CRM

Client relationships, quotations, invoices, payments, jobs, quick repair jobs,
inventory and purchasing for Frieden Proxy (Pvt) Ltd.

## What this version adds

- **Quick jobs & repairs** – log walk-in repairs, add charges day by day, record costs and customer payments, print a repair bill. Profit per job is calculated (charges minus costs).
- **Sales & profit** – one page combining invoiced projects and Quick Jobs, with daily and per-job profit.
- **Pending approvals** – a tab listing every quotation waiting for a decision, with Approve and Return buttons. The Platform Owner can approve their own quotations.
- **One-click invoice** – an accepted quotation becomes an issued invoice with one button.
- **New document design** – quotations, invoices, purchase orders and repair bills all use the supplied quotation layout.
- **Purchase orders** – type a new supplier or item right on the form, add as many lines as needed, and download a PDF to send to the supplier.
- **Access control** – the Platform Owner can switch any ability on or off per person (not only add), grouped by area.
- Larger text and a slightly roomier layout.

## Roles

Platform Owner (everything), Management, Technical Team, Worker. Use
**Access control** to tune what each person can do.

## Deploy: GitHub then Railway

1. Put the contents of this folder at the root of a **private** GitHub repo (`Dockerfile`, `app.py`, `requirements.txt` must be at the top level).
2. Railway → **New Project → Deploy from GitHub repo** → pick the repo.
3. In the project, **+ Add → Database → PostgreSQL**.
4. Open the web service → **Variables** and add:

| Variable | Value |
|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
| `SECRET_KEY` | random text, 40+ characters |
| `APP_ENV` | `production` |
| `COOKIE_SECURE` | `true` |
| `APP_TIMEZONE` | `Asia/Colombo` |
| `OWNER_EMAIL` | the owner login email |
| `OWNER_PASSWORD` | 16+ characters |
| `OWNER_NAME` | `Frieden Proxy Platform Owner` |

5. **Settings → Networking → Generate Domain**, then open the address and sign in.
6. Add team members under **Users & accounts**, then tune them under **Access control**.

There are no default users. The only account that exists is the owner created
from `OWNER_EMAIL` / `OWNER_PASSWORD`. Never commit passwords to GitHub.

Updating an existing deployment: replace the repo files and push to `main`.
New database columns and tables are added automatically at start-up; existing data is kept.

## Local development

```
pip install -r requirements.txt
python app.py            # SQLite, http://localhost:5000
python -m pytest         # tests
```
