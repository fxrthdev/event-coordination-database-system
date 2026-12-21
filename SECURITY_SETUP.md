# Security setup

## 1. Configure secrets

Before configuring the application, open XAMPP Control Panel and start **MySQL**
and **Apache**. Open `http://localhost/phpmyadmin` and confirm that the
`event_coordination_db` database exists. The database name must match `DB_NAME`
in `.env`.

Copy `.env.example` to `.env` and set the MySQL password used by XAMPP:

```powershell
Copy-Item .env.example .env
```

Generate three independent secrets in PowerShell:

```powershell
python -c "import secrets,base64; print('JWT_SECRET_KEY='+secrets.token_urlsafe(48)); print('UI_STORAGE_SECRET='+secrets.token_urlsafe(48)); print('DATA_ENCRYPTION_KEY='+base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

Paste each generated value into the matching `.env` entry. Keep `.env` private and backed up securely. **Losing `DATA_ENCRYPTION_KEY` makes encrypted database values unrecoverable.** Do not change it after migration unless you perform a planned key rotation.

For the local XAMPP default with no MySQL password, leave `DB_PASSWORD=` empty. For other environments, use a dedicated MySQL account with access only to this database.

Install the project dependencies before running the migration:

```powershell
.\venv\Scripts\pip.exe install -r requirements.txt
```

## 2. Back up and encrypt existing data

Make a full backup of `event_coordination_db` in phpMyAdmin before migration. With `.env` configured, run:

```powershell
.\venv\Scripts\python.exe backend\migrate_sensitive_data.py
```

Confirm by typing `ENCRYPT`. This widens the protected columns and encrypts existing values with AES-256-GCM. It can be rerun safely if interrupted. Afterward, database backups must be protected too.

The app encrypts only fields that identify people or expose financial or location details: administrator and client names/emails/phone numbers, staff and vendor contacts, venue locations, payment amounts/dates, and expense amounts/dates/descriptions. Passwords are stored as scrypt hashes. Event names, schedules, statuses, service names/prices, and venue names/rates remain readable for reporting and filtering. Keyed lookup fields preserve indexes on administrator/client email and client name without storing those values in readable form. The migration stops with an explanation if it finds an unsupported index on an encrypted column; review that index before retrying. IDs, statuses, password hashes, and foreign keys remain available for authentication or relational queries.

## 3. Create the first admin

The `admins` table must exist. From the project root, run:
```powershell
.\venv\Scripts\python.exe backend\create_admin.py
```

The script asks for an administrator name, email, and password. Passwords must be at least 12 characters and are stored as scrypt hashes. Additional accounts can be created from the app's **Administrators** page.

## 4. Start the app

Run the API and UI in separate terminals:

```powershell
.\venv\Scripts\uvicorn.exe main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```powershell
.\venv\Scripts\python.exe frontend\nice.py
```

Sign in using the first admin account. Keep the API bound to localhost unless you have configured HTTPS, firewall rules, and appropriate CORS origins.

## Security behavior

- Every API endpoint except `/health` and `/auth/login` requires an active admin bearer token.
- Admin tokens expire after eight hours; deactivated accounts and password resets invalidate existing tokens.
- All admins have the same full-access role. Admin creation, password resets, sign-ins, and successful data mutations are recorded in `audit_logs`.
- Audit logs store a keyed IP fingerprint rather than a readable IP address.
- Login attempts are temporarily rate-limited by source IP.
- SQL database credentials, signing secrets, and encryption keys are read from `.env`; do not commit that file.
