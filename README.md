# Event Coordination System

A desktop-style event coordination application for managing events, administrators,
clients, assignments, payments, expenses, vendors, and venues.

## Stack

- FastAPI backend
- NiceGUI frontend
- MySQL/MariaDB database
- AES-256-GCM protection for configured sensitive fields

## Setup

GitHub stores the application source code, not the live MySQL database or local
`.env` secrets. The database must be created and loaded separately on every
computer or server that runs the application.

1. Install and open XAMPP.
2. In the XAMPP Control Panel, start **MySQL** and **Apache**.
3. Open `http://localhost/phpmyadmin` and create a database named
   `event_coordination_db`, or use the same database name configured in `.env`.
4. Copy the environment template and configure the database and application
   secrets:

   ```powershell
   Copy-Item .env.example .env
   ```

5. Use [SECURITY_SETUP.md](SECURITY_SETUP.md) to generate secrets and create the
   first administrator.
6. For an existing database, import a MariaDB/MySQL backup from phpMyAdmin
   or run the migration scripts described in [SECURITY_SETUP.md](SECURITY_SETUP.md).
   Cloning the repository and creating `.env` do not create or populate MySQL tables.
7. Create and activate a virtual environment.
8. Install dependencies:

   ```powershell
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

9. Start the API:

   ```powershell
   .\venv\Scripts\uvicorn.exe main:app --app-dir backend --host 127.0.0.1 --port 8000
   ```

10. Start the frontend in a separate terminal:

   ```powershell
   .\venv\Scripts\python.exe frontend\nice.py
   ```

## Tests

```powershell
.\venv\Scripts\python.exe -m pytest -q
```

## Security

- Do not commit `.env` or database backups.
- Keep `DATA_ENCRYPTION_KEY` backed up and unchanged after migration.
- Run the API locally unless HTTPS, firewall rules, and CORS restrictions are configured.
- Review [SECURITY_SETUP.md](SECURITY_SETUP.md) before deployment.
