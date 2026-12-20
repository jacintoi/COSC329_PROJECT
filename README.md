# Exam study planner

A local decision tool for exam study. It scores intensive study, light review, and rest with a discrete Bayesian network, then places non-overlapping study blocks on a fixture calendar, a local library calendar, or Google Calendar.

The probabilities are illustrative assignment assumptions. They are not estimates from student data.

## Purpose

Use this project to:

- Decide whether today should be intensive study, light review, or rest for one exam.
- Import several exams, attach readable materials, and preview a shared schedule.
- Keep personal calendar events in place. The app only creates, updates, or deletes events it owns.

## Key features

- Exact Bayesian inference with pgmpy variable elimination.
- Three named models: Balanced, Exam Focus, and Stress-Sensitive.
- Canvas candidate import from a fixture or a personal access token.
- Google Calendar free/busy reads and app-owned event writes after OAuth.
- CSV import, materials, estimated checklist tasks, and weekly study hours.
- React dashboard and a credential-free CLI demo.
- Docker Compose serving the built dashboard on port 8080.

## Technology stack

| Layer | Tools |
| --- | --- |
| Decision model | Python 3.11+, pgmpy |
| API | FastAPI, Uvicorn |
| Dashboard | React 19, Vite |
| Integrations | Canvas REST API, Google Calendar API, Google OAuth |
| Tests | pytest, pytest-cov, Node test runner |
| Quality | Ruff, mypy |
| Packaging | Docker, Docker Compose |

## Architecture overview

```mermaid
flowchart LR
  CLI[CLI] --> Planner[plan_study]
  UI[React dashboard] --> API[FastAPI]
  API --> Library[library.json]
  API --> Planner
  Planner --> Bayes[Bayesian network]
  Planner --> Schedule[Free-slot search]
  Planner --> Store[Calendar store]
  Store --> Fixture[Fixture / local calendar]
  Store --> Google[Google Calendar]
  API --> Canvas[Canvas API or fixture]
```

The CLI and dashboard share the same planner. Preview never writes to Google Calendar. Apply and dashboard commit recheck the slot, then write only app-owned events.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for components and data flow.

## Screenshots

No screenshot files are stored in this repository. After the dashboard is running, the main surfaces are Schedule, Bayesian model, and Compare models.

## Prerequisites

- Python 3.11 or newer
- Node.js 20 or newer and npm
- Optional: Docker Desktop
- Optional live integrations: Canvas token, Google OAuth client, designated test calendar

## Installation

Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
cd web
npm install
cd ..
```

macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -r requirements-dev.txt
cd web && npm install && cd ..
```

The offline demo and automated tests need no Canvas or Google credentials.

Detailed steps: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Environment variables

Copy `.env.example` to `.env`. `.env` is gitignored. Do not put secrets in React, a `VITE_` variable, or a Docker build argument.

| Variable | Purpose |
| --- | --- |
| `GOOGLE_CLIENT_ID` | Web OAuth client id for the dashboard Connect button |
| `GOOGLE_CLIENT_SECRET` | Web OAuth client secret, backend only |
| `GOOGLE_REDIRECT_URI` | Must be `http://localhost:8080/api/auth/google/callback` for the browser flow |
| `GOOGLE_CALENDAR_ID` | Destination calendar for writes |
| `GOOGLE_ACCESS_TOKEN` | Optional short-lived token instead of the stored OAuth token |
| `GOOGLE_TOKEN_PATH` | Token file path. Default: `%USERPROFILE%\.study_planner\google_token.json` |
| `GOOGLE_CREDENTIALS_PATH` | Installed-app OAuth client JSON stored outside the repo |
| `CANVAS_BASE_URL` | Canvas host, for example `https://canvas.example.edu` |
| `CANVAS_API_TOKEN` | Canvas personal access token |
| `CANVAS_COURSE_ID` | Optional course id. If omitted, live Canvas listing walks active courses |
| `STUDY_PLANNER_WEB_DIST` | Built dashboard directory served by FastAPI |
| `STUDY_PLANNER_LIVE_WRITE` | Set to `1` to allow the live-check write probe |

## Run locally

Credential-free demo. The clock is fixed at 2026-12-01 09:00 America/Denver:

```powershell
.\.venv\Scripts\python.exe -m study_planner demo
```

Dashboard API, then the web app in a second terminal:

```powershell
.\.venv\Scripts\python.exe -m study_planner dashboard
```

```powershell
cd web
npm run dev
```

Open http://127.0.0.1:5173. The API listens on http://127.0.0.1:8765.

Dry run from a fixture calendar:

```powershell
.\.venv\Scripts\python.exe -m study_planner plan --calendar-fixture fixtures/open_day.json --exam-name "Networks midterm" --exam-start 2026-12-01T21:00:00-07:00 --concept "Search|hard|low" --concept "Bayes nets|hard|low" --concept "Elimination|hard|low" --stress low --now 2026-12-01T09:00:00-07:00 --timezone America/Denver
```

Each concept is `Name|easy-or-hard|observation`. Leave the observation blank when you have no evidence: `Inference|hard|`.

## Use the application

1. Import `examples/exam_import_template.csv`, load Canvas candidates, or add one exam.
2. Open an exam, set three concepts and stress, and attach files, links, or notes.
3. Generate a preview. Earlier exams take a contested slot first.
4. Confirm one block or every proposed block.

Without Google credentials, confirmed events stay in `data/library.json`. With `GOOGLE_CALENDAR_ID` and a token, the same preview writes to that calendar after checking the slot again. Private notes and uploaded file text stay in the app.

Step-by-step usage: [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
cd web
npm test
```

Coverage:

```powershell
.\.venv\Scripts\python.exe -m pytest --cov=study_planner --cov-report=term-missing --cov-report=html
```

Lint, format, and types:

```powershell
.\.venv\Scripts\ruff.exe check study_planner tests
.\.venv\Scripts\ruff.exe format --check study_planner tests
.\.venv\Scripts\mypy.exe study_planner
```

See [docs/TESTING.md](docs/TESTING.md).

## Production build

```powershell
cd web
npm run build
cd ..
$env:STUDY_PLANNER_WEB_DIST = (Resolve-Path web\dist)
.\.venv\Scripts\python.exe -m uvicorn study_planner.server:app --host 127.0.0.1 --port 8080
```

## Docker

```powershell
docker compose up --build
```

The app is then at http://localhost:8080. Compose passes OAuth and Canvas values at runtime. A Google write happens only when `GOOGLE_CALENDAR_ID` and an access token are available to the container.

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## API

The dashboard talks to `/api/*`. Preview and compare do not write calendar events. Commit writes only after a preview exists.

See [docs/API.md](docs/API.md).

## Project directory structure

```text
study_planner/     Python planner, API, Canvas, and Google Calendar clients
web/               React dashboard
tests/             Unit, integration, end-to-end, security, and regression tests
fixtures/          Offline calendars and Canvas payloads
examples/          CSV template and exam notes
docs/              Architecture, install, usage, API, testing, and deployment
data/              Local library, created at runtime and gitignored
```

## Demo results

The table is the output of `study_planner.demo.format_results_table`. Study hours are 09:00–22:00 America/Denver. Planning time is 2026-12-01 09:00. Google Calendar is not contacted.

| Scenario | Inputs | EU intensive | EU light | EU rest | Winner | Calendar operation |
| --- | --- | ---: | ---: | ---: | --- | --- |
| 1. Struggling student, near exam | mastery low/low/low, difficulties hard, stress low, exam today (near), open study day | 44.00 | 11.60 | -0.80 | intensive | create 2026-12-01 09:00–14:00 MST |
| 1b. Rerun of the struggling plan | same evidence and the same fixture calendar as scenario 1 | 44.00 | 11.60 | -0.80 | intensive | unchanged 2026-12-01 09:00–14:00 MST |
| 2. Moderate preparation | mastery high/high/low, stress low, exam in 5 local days (later), open study day | 65.20 | 72.80 | 64.00 | light | create 2026-12-01 09:00–10:00 MST |
| 3. Advanced student, high stress | mastery high/high/high, stress high, exam in 5 local days (later), fixture already has an app intensive block plus a club meeting | 58.00 | 68.00 | 72.00 | rest | delete 1 app block for this exam on this local day |
| 4a. Unobserved mastery, easy concepts | mastery unobserved, all difficulties easy, stress low, exam later, open study day | 67.59 | 75.57 | 72.70 | light | create 2026-12-01 09:00–10:00 MST |
| 4b. Unobserved mastery, hard concepts | same names, stress, day, and calendar as 4a; only the three difficulties change from easy to hard | 49.46 | 38.05 | 32.12 | intensive | create 2026-12-01 09:00–14:00 MST |
| 5. Calendar blocks intensive study | same evidence as scenario 1; the fixture's longest free block is 1 hour, so a 5-hour block does not fit | 44.00 | 11.60 | -0.80 | light | create 2026-12-01 12:00–13:00 MST |

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `pytest` cannot import `study_planner` | Run commands from the repository root with the virtualenv Python |
| Dashboard page loads but API calls fail | Start `python -m study_planner dashboard` before `npm run dev` |
| Canvas list uses sample exams | `CANVAS_BASE_URL` and `CANVAS_API_TOKEN` are unset, so the fixture is used |
| Connect Google Calendar is unavailable | Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`, then restart the backend |
| Apply mode refuses to run | Pass `--calendar-id` or set `GOOGLE_CALENDAR_ID`, and do not combine `--apply` with `--calendar-fixture` |
| Docker page is empty | Rebuild with `docker compose up --build` so `web/dist` is copied into the image |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Use Conventional Commits and keep tests independent of real credentials.

## License

No license has been selected yet. Ask the repository owner before adding one.

## Security

Do not commit `.env`, OAuth client files, or token files. Report vulnerabilities as described in [SECURITY.md](SECURITY.md).
