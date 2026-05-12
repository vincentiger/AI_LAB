# AI ERP New Computer Setup

This project is easiest to move when each new computer creates its own local runtime files and keeps `.env` machine-specific.

## 1. Clone the repository

```powershell
Set-Location C:\ai_erp_itac
git clone https://github.com/vincentiger/AI_LAB.git
Set-Location C:\ai_erp_itac\AI_LAB
```

## 2. Create the local environment file

Copy `.env.example` to `.env`, then fill in the database settings for that computer.

```powershell
Copy-Item .env.example .env
```

You can also use the one-click installer first:

```powershell
Set-Location C:\ai_erp_itac\AI_LAB
.\setup_new_computer.bat
```

Use one of these database patterns:

- SQL login

```env
DB_TRUSTED=no
DB_SERVER=127.0.0.1
DB_DATABASE=itac
DB_UID=your_sql_user
DB_PWD=your_sql_password
```

- Windows authentication

```env
DB_TRUSTED=yes
DB_SERVER=127.0.0.1
DB_DATABASE=itac
DB_UID=
DB_PWD=
```

If SQL Server is a named instance, `DB_SERVER` may need a value like `127.0.0.1\SQLEXPRESS` or `HOSTNAME\SQLEXPRESS`.

## 3. Recreate the Python virtual environment on the new computer

Do not reuse a copied venv from another machine.

```powershell
py -3 -m venv .venv_local
.venv_local\Scripts\python.exe -m pip install --upgrade pip
.venv_local\Scripts\python.exe -m pip install -r requirements.txt
```

## 4. Install frontend dependencies

```powershell
npm install
```

## 5. Start the backend directly for first-time verification

Run this in a dedicated PowerShell window and leave it open:

```powershell
Set-Location C:\ai_erp_itac\AI_LAB\backend
$env:PYTHONPATH = 'C:\ai_erp_itac\AI_LAB\backend'
$env:USE_SOCKETIO = '0'
& 'C:\ai_erp_itac\AI_LAB\.venv_local\Scripts\python.exe' -m waitress --host=127.0.0.1 --port=8080 server:app
```

Expected result:

```text
Serving on http://127.0.0.1:8080
```

If you see SQL login errors:

- `08001`: wrong server or instance name, or SQL Server is not reachable
- `18456`: SQL Server is reachable, but the login or password is wrong

## 6. Start the full local stack

After backend verification succeeds, you can use:

```powershell
Set-Location C:\ai_erp_itac\AI_LAB
.\startup.bat
```

Then open:

`http://127.0.0.1:81/ai/`

## 7. What changed in this repo

The batch launchers now start the backend from the `backend` directory using `server:app`.
This avoids the earlier `ModuleNotFoundError: No module named 'path_config'` failure that happened when starting from the repo root with `backend.server:app`.

## 8. What the one-click installer does

`setup_new_computer.bat` will:

- check `git`, `npm`, and Python
- create `.env` from `.env.example` when missing
- create `.venv_local`
- install `requirements.txt`
- run `npm install` in `frontend`
- remind you to finish database settings before startup
