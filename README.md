# METALYUM Giriş-Çıkış — Employee Attendance System

A lightweight, installable web app for recording daily employee attendance at a factory gate.
Built with **Flask + SQLite** and a single-file vanilla JS front end. Turkish / Arabic interface (RTL supported).

> Personel Giriş Takip Sistemi · نظام حضور العاملين

## Features

- **Gate screen (security guard):** tap a name, confirm the time with an on-screen keypad (defaults to the current server time), done.
- **Entry only:** exit defaults to 18:00; only early leave ("permission") records an exit time.
- **Tiles view:** absent / present / late / left, with live counts; undo for mistaken taps.
- **Roles:** manager (`adm`) has full access and reports; guard (`grd`) can record today's entries and add people only.
- **Reports:** daily and weekly attendance, lateness, worked hours, attendance rate. Saturday is part-time (absence never counted).
- **Installable PWA:** add to the home screen on Android/iOS, works like an app.
- **Privacy-first:** no biometric data. Server-authoritative time (UTC+3), soft-delete of employees (history is kept).
- **Backups:** one-click database download or CLI command.

## Tech stack

Python 3 · Flask 3 · SQLite (WAL) · vanilla JS/CSS (single `static/index.html`) · PWA manifest

## Quick start (local)

```bash
pip install -r requirements.txt
export ATT_INSTANCE=./data
export ATT_SECRET=$(python -c "import secrets;print(secrets.token_hex(32))")
python app.py adduser manager --role adm --name "Manager"   # prompts for a password (min 8)
python app.py adduser guard   --role grd --name "Guard"
python app.py run --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000`. Behind HTTPS set `ATT_HTTPS=1` (secure cookies).

## Configuration

| Variable | Purpose |
|---|---|
| `ATT_INSTANCE` | Folder holding the SQLite database |
| `ATT_SECRET` | Session secret — keep it private and constant |
| `ATT_HTTPS` | Set to `1` when served over HTTPS |

## Deploying on PythonAnywhere

1. Upload the files and `pip install Flask` in a virtualenv.
2. In the Web tab's WSGI file: `from app import app as application`, and set the environment variables above at the top.
3. Create users from a Bash console with `python app.py adduser ...`.
4. On a free account, press **Run until 1 month from today** every month.

## Backup

Manager → Employees → **Download backup**, or `python app.py backup`. Keep weekly copies.

## Security notes

- Never commit `ATT_SECRET`, passwords, or `*.db` files (already in `.gitignore`).
- Use strong, different passwords for manager and guard; keep the manager login off the guard device.
- Staff must be informed about data processing (KVKK).

## Status

In production use as a pilot at an aluminium-can factory (Ankara). Student project — feedback welcome.
