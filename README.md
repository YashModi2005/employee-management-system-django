# Employee Management System

A Django-based Employee Management System with three roles:

| Role | Who | Can do |
|---|---|---|
| **Admin** | Superusers, or anyone given the *"Can manage employees and managers in every department"* permission | Manage departments, managers and all employees; see company-wide stats |
| **Manager** | Members of the **Managers** group | Manage employees in their own department only |
| **Employee** | Users with an employee profile | View their own profile |

There is no public sign-up. The admin creates departments and managers; admins and managers create employees.
Managers are not Django "staff", so they cannot log in to `/admin/`.

Roles and permissions live in `employees/permissions.py`. To give someone (e.g. an HR lead) admin rights
without making them a superuser, open `/admin/` → Users → that user and add the
`manage_all_departments` permission plus the add/change/delete employee profile permissions.

## Features
- **Employees & departments:** add, edit, delete, search, paginated lists, Excel export.
- **Leave management:** employees apply for leave and see their balance; managers approve or reject
  for their department (admins for everyone); emails go out on request and on decision.
  - Default leave types: Casual 12, Sick 10, Earned 15 days per year, and Unpaid (no limit).
    Change them in `/admin/` → Leave types.
  - Only working days count. Weekends are Saturday and Sunday by default; for a 6-day week set
    `LEAVE_WEEKEND_DAYS=6` in `.env`.
  - Requests cannot overlap, cannot exceed the remaining balance (pending requests count), and must
    stay within one calendar year. Approval checks the balance again.
  - Employees can cancel a pending request, or approved leave that hasn't started yet.
- **Attendance:** employees check in and out from their dashboard; managers see who is present,
  on leave or absent for any day, and export a month to Excel.
- **Excel exports** of employees, attendance (per month) and leave (per year). Managers only get
  their own department.

## Tech Stack
- Python 3.10+
- Django 5.2 LTS
- SQLite (development) / PostgreSQL (production)
- django-axes (login brute-force protection)
- WhiteNoise (static files), Gunicorn (web server), Docker
- openpyxl (Excel export)
- Bootstrap 5, Chart.js

## Project Structure
- `EMS_Styled/` – project settings and URLs
- `employees/` – the app (models, forms, views, tests)
- `templates/` – HTML templates
- `static/` – CSS

## Run Locally (Windows)
```powershell
git clone https://github.com/YashModi2005/employee-management-system-django.git
cd employee-management-system-django
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# 1. Create your local settings file and put a real secret key in it
copy .env.example .env
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
#    -> paste the output as DJANGO_SECRET_KEY in .env

# 2. Create the database and your admin account
python manage.py migrate
python manage.py createsuperuser

# 3. Start the server
python manage.py runserver
```
Open http://127.0.0.1:8000, log in as admin, then add managers and employees.
Five departments (IT, Human Resources, Finance, Sales, Marketing) are created on the first `migrate`;
add, rename or delete departments from the admin dashboard.

**Upgrading an existing database:** `python manage.py migrate` copies each employee's and manager's
old department into the new Department table and moves existing managers into the Managers group.
Back up `db.sqlite3` before running it.

## Run Tests
```powershell
python manage.py test employees
```

## Passwords
- Users can reset a forgotten password by email ("Forgot password?" on every login page). This only
  works for accounts that have an email address; otherwise an admin or manager sets a new password
  from the Edit page.
- Logged-in users can change their password from the menu under their name.
- Without `EMAIL_HOST` in `.env`, emails are printed in the terminal running the server instead of
  being sent (handy for development). Configure your company's SMTP server for real use.

## Deploying

### With Docker (recommended)
Needs Docker and Docker Compose on the server.
1. Copy `.env.example` to `.env` and set at least: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`,
   `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `POSTGRES_PASSWORD`, and the `EMAIL_*` values.
2. Start it (this builds the image, starts PostgreSQL, and runs migrations):
   ```bash
   docker compose up -d --build
   docker compose exec web python manage.py createsuperuser
   ```
3. Put HTTPS in front of port 8000 (Nginx, Caddy, or your cloud provider's load balancer) and set
   `DJANGO_BEHIND_PROXY=True`. Once HTTPS works, raise `DJANGO_HSTS_SECONDS` to `31536000`.
4. Logs: `docker compose logs -f web`. Health check for uptime monitors: `https://your-domain/healthz/`.

### Without Docker (any Linux server)
```bash
pip install -r requirements.txt
export DATABASE_URL=postgres://USER:PASSWORD@HOST:5432/DBNAME   # plus the other .env values
python manage.py migrate
python manage.py collectstatic --noinput
gunicorn EMS_Styled.wsgi:application --bind 0.0.0.0:8000 --workers 3
```

Before going live, run `python manage.py check --deploy`.

## Backups
```powershell
python manage.py backup                       # writes backups\ems-YYYYmmdd-HHMMSS.json.gz, keeps the last 14
python manage.py loaddata backups\ems-<date>.json.gz   # restore into a migrated database
```
- With Docker: `docker compose exec web python manage.py backup` (files appear in `./backups`).
- Run it every day: Windows Task Scheduler, or cron on Linux, e.g.
  `0 2 * * * cd /srv/ems && docker compose exec -T web python manage.py backup`.
- Copy the backup files to another machine or cloud storage. A backup on the same disk does not
  protect you if that disk fails.
- **Test a restore** now and then on a separate copy, so you know the backups work.

## Public Demo

Live demo: https://employee-management-system-tau-virid.vercel.app — one-click sign-in on the home page.

| Role | Username | Password |
|---|---|---|
| Admin | `demo_admin` | `Demo@2026` |
| Manager | `demo_manager` | `Demo@2026` |
| Employee | `DEMO001` (employee number) | `Demo@2026` |

Demo mode is switched on with `DJANGO_DEMO_MODE=True`. It shows these logins on the sign-in pages,
protects the three demo accounts from being edited, deleted or re-passworded, and is rebuilt every
day at 10:00 IST by Vercel Cron (`/cron/reset-demo/`, protected by `CRON_SECRET`).
The demo admin is not a superuser, so it cannot open Django's `/admin/`.

**Never enable demo mode on a deployment with real data:** `python manage.py seed_demo` deletes
every account that is not a superuser before building the sample company.

## Security Notes
- Secrets live in `.env` (never committed). `DJANGO_DEBUG` must be `False` on any server.
- After 5 failed logins, a username + IP pair is locked out for 1 hour. To unlock early: `python manage.py axes_reset`.
- Set `DJANGO_ADMINS` to get an email with details whenever the site has an error.
