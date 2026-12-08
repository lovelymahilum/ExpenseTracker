# Personal Expense Tracker (flexible budget version)

Django web app (for users) + Tkinter administrative dashboard (for administrators), sharing one project and one set of rules (`tracker/services.py`).

## Run from a fresh start
```
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py makemigrations tracker
python manage.py migrate
python manage.py runserver
```
1. Open http://127.0.0.1:8000/register/ and create an account. Anyone can register; every account only sees its own data.
2. Budget plan page: say how you get your money (every month, every week, or every school day), enter the amount, and confirm or edit the percentages (default 60/20/10/10, must total 100).
3. Categories page: add categories under each bucket.
4. Administrator (optional): `python manage.py createsuperuser`, then in a second terminal (same virtual environment) `python admin_dashboard.py` and log in with that account.

Linux may need `sudo apt install python3-tk`. If the server address changes, edit `API` at the top of `admin_dashboard.py`.

## Layout
- `tracker/models.py` BudgetPlan, Category, Expense
- `tracker/services.py` `month_summary` (budget math) and `filter_expenses` (shared by web list and API)
- `tracker/forms.py` `BudgetPlanForm.clean()` enforces the 100% rule for web and API
- `tracker/views.py` web pages, `tracker/api.py` JSON API (8-hour signed tokens, used by the website's data and by the login of the Tkinter admin)
- `tracker/admin_api.py` staff-only API for the administrative dashboard (accounts only, see below)
- `admin_dashboard.py` the Tkinter administrative dashboard (standalone file)
- Dashboard has a bar chart (allocated vs spent per bucket); Expenses is paged (20 per page), searchable and filterable, and has a Download CSV button (all matching rows, respects the filters)
- Budget plans are per month: a plan starts in the month you save it and carries forward; earlier months keep their own plan (`MonthlyPlan` model, migration 0002)
- Forgot password: `/forgot-password/` emails a one-hour link. By default the email is printed in the `runserver` terminal (console backend); registration now asks for a unique email
- Hamburger menu (top right); on phones it also holds Dashboard, Expenses, Categories and Budget plan. It shows your username and email, a Profile page (change your email, change your password, delete your account) and Log out
- `tracker/tests.py` checks the 100% rule, over-budget math, PROTECT delete, per-account privacy and token rules and the admin privacy rules (`python manage.py test`)

## Design
- One neutral, uniform look on the website and the Tkinter dashboard: slate-blue on light grey, the same colour for every bucket. Red is used only for over-budget.
- Website styles live in `tracker/static/tracker/style.css` (change the colours at the top, in `:root`). Tkinter colours are the constants at the top of `admin_dashboard.py`.
- The dashboard's hero is a strip of the month's income cut into the four buckets; the dark part of each piece is what is spent.
- Fonts (Bricolage Grotesque, Figtree) load from Google Fonts; offline, the browser falls back to the system font.

## Notes
- Admin is limited by design: an administrator is a user with `is_staff=True`; `django.contrib.admin` (the browser admin site) is not installed. Staff accounts get no extra access to anyone's finances, through the Tkinter dashboard or the normal API (`AdminCannotReadUserDataTests`).
- Normal users never get a Tkinter screen: they use the website only. Only administrators log in to `admin_dashboard.py`.
- Editing the budget plan never writes to the expense table.
- A category that still has expenses cannot be deleted.
- **"Spent" includes Savings**: everything you record in a bucket counts as spent from that bucket's plan. For Savings that means money you set aside, not money lost. The dashboard says this in a one-line note under the paycheck strip (the `<p class="note">` in `dashboard.html`; delete it if you do not want it).
- Accounts: register, log in, forgot password (one-hour email link), change email, change password (`/password-change/`, asks for the old password and keeps you logged in) and delete your own account (`/account/delete/`, asks for the password and removes only your own data).
- Friendly 404 and 500 pages replace Django's default error pages when `DEBUG` is off.

## Putting it on a real server
The defaults are a classroom build (DEBUG on, emails printed in the terminal, local address only). For a real website, set these environment variables, run the migrations, then serve with a production server (for example gunicorn behind nginx, or a host such as PythonAnywhere or Render) over HTTPS:

| Variable | Meaning |
|---|---|
| `DJANGO_DEBUG=0` | turn off debug; the app then refuses to start without a secret key |
| `DJANGO_SECRET_KEY` | a long random secret (never commit it) |
| `DJANGO_ALLOWED_HOSTS` | your domain, comma separated, e.g. `expenses.example.com` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://expenses.example.com` |
| `DJANGO_BEHIND_PROXY=1` | only if a trusted proxy terminates HTTPS and sets `X-Forwarded-Proto` |
| `DJANGO_EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DJANGO_FROM_EMAIL` | real email for password-reset links |

With `DJANGO_DEBUG=0` the site also turns on secure cookies, an HTTPS redirect, HSTS and `nosniff`. Run `python manage.py collectstatic` so the web server can serve the CSS from `staticfiles/`. SQLite is fine for a small site; use PostgreSQL for many users. Not included (say so if asked): login attempt limits, email verification and automatic backups.

## Website layout
The website is an app layout: a sidebar (Dashboard, Expenses, Categories, Budget plan, Profile, Log out) and a content area. On a phone the sidebar slides in from a menu button. The dashboard shows the paycheck strip, one tile per bucket, planned vs spent, where it went (donut), spending by day, and the latest expenses. The tiles and the chart boxes share one 4-column grid, so their edges line up. The page background is the only gradient; every box, bar and chart uses one pastel blue. All colours are at the top of `tracker/static/tracker/style.css`.

## Administrative dashboard (Tkinter)
- Run: `python manage.py runserver`, then `python admin_dashboard.py`, and log in with an administrator account (`python manage.py createsuperuser`). A normal account is refused.
- **Overview**: six equal boxes (accounts, active, deactivated, administrators, new in 30 days, logged in in 30 days), a chart of new accounts per month, an account-status chart and a privacy note. All boxes sit on one 6-column grid, so edges line up and every gap is the same width.
- **Users**: search by username or email, activate / deactivate an account, email a password-reset link. Table shows username, email, status, role, joined and last login only.
- **What an administrator can NOT do**: see anyone's income, expenses, categories, budget plan or any spending total (not even system-wide), see or set a password, delete an account or its data, or change their own account from the dashboard. `tracker/admin_api.py` never returns that data, so the window could not show it.
- **Why accounts only**: the system stores people's salary. Account management (who can log in) is useful to run the system; financial data is private to each user. A deactivated user cannot log in or use an old token.
- **How it talks to Django**: `admin_dashboard.py` never opens the database. It sends JSON over HTTP to `/api/login/` and `/api/admin/...` with an 8-hour signed token; `admin_required` checks the token and `is_staff` (403 otherwise). When the token expires the window returns to the login screen.
- **Defense notes**: models stay user-owned (every record has a `user` foreign key), every user API view filters by `request.user`, and the admin API reads only the `User` table. Tests: `AdminApiTests` (roles, no leaks, search, deactivate, no delete, reset email) and `AdminCannotReadUserDataTests` (staff cannot read or change another user's records).

## For students who get an allowance, not a monthly paycheck
- The Budget plan page asks **how you get your money**: every month, every week, or every school day (with how many school days a week).
- The dashboard has a **Week | Month** switch with previous / next arrows. A week is Monday to Sunday. Income, the four buckets, the charts and the latest expenses all follow the period you pick.
- How the numbers are worked out: income is split into a per-day amount (monthly: amount / days in that month, weekly: amount / 7, school days: amount x school days per week / 7) and added up for any week or month. So a weekly allowance of 500 gives exactly 500 in every week, and a monthly income gives the full amount in every month.
- A plan still starts in a month and carries forward; a week that crosses two months uses each month's plan for its own days.
- Existing accounts are unchanged: their old monthly income becomes "every month" (migration `0003_income_period`). Run `python manage.py migrate`.
