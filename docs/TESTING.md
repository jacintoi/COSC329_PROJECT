# Testing

Tests are independent, use fixture calendars, and mock Canvas and Google HTTP. They do not use production databases or real credentials. `tests/conftest.py` clears credential environment variables for every test.

## Layout

| Path | Kind |
| --- | --- |
| `tests/test_bayes.py`, `tests/test_schedule.py`, `tests/unit/` | Unit tests |
| `tests/test_integrations.py`, `tests/integration/` | Mocked Canvas/Google and API/CLI integration |
| `tests/e2e/` | Dashboard workflow: demo, preview, conflict, local commit |
| `tests/regression/` | Calendar ownership, Canvas start times, upload storage |
| `tests/security/` | Secret handling, upload limits, private notes |
| `tests/test_batch.py`, `tests/test_models.py`, `tests/test_calendar_and_demo.py` | Multi-exam and model behavior |
| `web/src/api.test.js` | Frontend API client |

## Commands

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pytest --cov=study_planner --cov-report=term-missing --cov-report=html
cd web
npm test
```

Coverage fails under 80%. The HTML report is written to `htmlcov/`.

## What is mocked

- Canvas pagination and error bodies
- Google free/busy, event list, insert, patch, and delete
- Dashboard library path, using pytest `tmp_path`

Live Canvas and Google checks are not part of the automated suite. Run `python -m study_planner live-check` only after configuring credentials. Add `--write-probe` only for a designated test calendar.

## Quality gates

```powershell
.\.venv\Scripts\ruff.exe check study_planner tests
.\.venv\Scripts\ruff.exe format --check study_planner tests
.\.venv\Scripts\mypy.exe study_planner
cd web
npm run build
```
