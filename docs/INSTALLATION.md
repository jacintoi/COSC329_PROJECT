# Installation

## Prerequisites

- Python 3.11 or newer
- Node.js 20 or newer
- npm
- Git
- Optional: Docker Desktop for the Compose path

Confirm the tools:

```powershell
py -3 --version
node --version
npm --version
```

## Python environment

From the repository root:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

On macOS or Linux, use `python3 -m venv .venv` and `.venv/bin/python`.

`requirements.txt` is the runtime set plus pytest. `requirements-dev.txt` adds coverage, Ruff, mypy, and pip-audit.

## Frontend

```powershell
cd web
npm install
```

Use `npm ci` in CI so the lockfile is authoritative.

## Environment file

```powershell
copy .env.example .env
```

Fill values only on your machine. Leave secrets empty until you have them. The application also reads process environment variables, and those win over `.env`.

## Verify the install

```powershell
.\.venv\Scripts\python.exe -m study_planner demo
.\.venv\Scripts\python.exe -m pytest
cd web
npm test
npm run build
```

The demo prints the offline scenario table. Tests must not need Canvas or Google credentials.

## Optional live credentials

1. Create a Canvas personal access token and set `CANVAS_BASE_URL` and `CANVAS_API_TOKEN`.
2. For CLI Google writes, store the OAuth client JSON outside the repo, set `GOOGLE_CREDENTIALS_PATH`, then run `python -m study_planner auth`.
3. For the dashboard Connect button, put the web client id and secret in `.env` and register `http://localhost:8080/api/auth/google/callback`.

## Docker

```powershell
docker compose up --build
```

Open http://localhost:8080. Compose reads `.env` from the project directory and does not copy it into the image.
