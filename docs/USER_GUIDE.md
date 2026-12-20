# User guide

## Offline demo

```powershell
.\.venv\Scripts\python.exe -m study_planner demo
```

This runs the credential-free scenarios and prints expected utilities, the chosen action, and the fixture calendar operation.

## Plan one exam from the CLI

Dry run:

```powershell
.\.venv\Scripts\python.exe -m study_planner plan --calendar-fixture fixtures/open_day.json --exam-name "Networks midterm" --exam-start 2026-12-01T21:00:00-07:00 --concept "Search|hard|low" --concept "Bayes nets|hard|low" --concept "Elimination|hard|low" --stress low --now 2026-12-01T09:00:00-07:00 --timezone America/Denver
```

Interactive entry:

```powershell
.\.venv\Scripts\python.exe -m study_planner plan --calendar-fixture fixtures/open_day.json
```

Canvas fixture:

```powershell
.\.venv\Scripts\python.exe -m study_planner canvas --canvas-fixture fixtures/canvas_candidates.json --now 2026-12-01T09:00:00-07:00
.\.venv\Scripts\python.exe -m study_planner plan --calendar-fixture fixtures/open_day.json --canvas-fixture fixtures/canvas_candidates.json --canvas-choice 1 --accept-suggested-start --concept "Search|hard|low" --concept "Bayes nets|hard|low" --concept "Elimination|hard|low" --stress low --now 2026-12-01T09:00:00-07:00
```

`unlock_at` is the only suggested start. `due_at` is a deadline and is not used unless you type that time yourself.

Apply to Google Calendar only after auth and a designated calendar id:

```powershell
.\.venv\Scripts\python.exe -m study_planner auth
.\.venv\Scripts\python.exe -m study_planner plan --apply --yes --calendar-id YOUR_TEST_CALENDAR_ID --exam-name "Networks midterm" --exam-start 2026-12-01T21:00:00-07:00 --concept "Search|hard|low" --concept "Bayes nets|hard|low" --concept "Elimination|hard|low" --stress low
```

## Dashboard

1. Start the API: `.\.venv\Scripts\python.exe -m study_planner dashboard`
2. Start the UI: `cd web` then `npm run dev`
3. Open http://127.0.0.1:5173

### Schedule tab

1. Set the planning clock, timezone, model, and weekly hours.
2. Import the CSV template, paste CSV, load Canvas exams, or add one exam.
3. Fix or skip invalid preview rows, then save the valid exams.
4. Open an exam. Save three concepts and stress. Attach a PDF, text file, URL, notes, or sample Canvas materials.
5. Suggest tasks from readable text, or add a manual task when a file has no accessible text.
6. Select exams and choose **Generate plan**.
7. Confirm one block or every proposed block.

**Load two-exam demo** fills DATA_O 405 and GISC_O 380 and places a Friday morning class on the local calendar. **Block the first proposed time** adds a personal event so you can see conflict handling. That personal event is not moved.

### Bayesian model tab

Select an exam to see the ten-variable network, the evidence, inferred mastery, and the worked expected-utility calculation.

### Compare models tab

Select exams and compare Balanced, Exam Focus, and Stress-Sensitive. Comparison refreshes the preview and does not write to the calendar.

## Evidence rules

- Mastery blank: unobserved
- `low` or `high`: used directly
- `practice:N`: high when N is at least 70
- `self:N`: 4–5 high, 1–2 low, 3 unobserved
- Stress: `low`, `high`, or 0–10. 6 or higher is high

## What stays private

Uploaded files, extracted file text, and note bodies stay in the local library. Calendar descriptions include the exam, tasks, estimated minutes, and resource titles or links.
