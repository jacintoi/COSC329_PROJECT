# API

The dashboard API is served by `study_planner.server:app`. Local development uses http://127.0.0.1:8765. Docker and the production static build use port 8080.

Successful responses are JSON unless noted. User mistakes return HTTP 400 with `{"detail": "..."}`. Google or Canvas failures that reach a handler return HTTP 502 with a redacted detail.

The API has no login. It is a local single-user tool. Do not expose it to an untrusted network.

## Health and auth

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/health` | `{"ok": true}` |
| GET | `/api/auth/google/status` | Client id, whether a secret is loaded, redirect URI, connected flag. Never returns the secret. |
| GET | `/api/auth/google` | Redirects to Google, or 400 if the client id or secret is missing |
| GET | `/api/auth/google/callback` | `code` and `state` query parameters. Redirects to `/?google=connected`, `denied`, or `error` |

## Import and exams

| Method | Path | Body / query | Result |
| --- | --- | --- | --- |
| GET | `/api/template.csv` | | CSV template download |
| POST | `/api/imports/preview` | `csv` or `rows`, optional `timezone` | Checked rows with `valid` and `errors` |
| POST | `/api/imports/save` | `rows`, optional `now`, `timezone` | `saved` exams and `skipped` rows |
| GET | `/api/exams` | `now`, `timezone` | Saved exams |
| PATCH | `/api/exams/{exam_id}` | `concepts` (exactly 3), `stress` | Updated exam |
| DELETE | `/api/exams/{exam_id}` | | `{"ok": true}` |

## Materials and tasks

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/api/exams/{exam_id}/materials/file` | Multipart `files`, `concepts`, optional `page_hint`. Each file must be 8 MB or smaller. |
| POST | `/api/exams/{exam_id}/materials` | `kind` is `note`, `url`, `canvas`, or `text` |
| DELETE | `/api/exams/{exam_id}/materials/{material_id}` | |
| POST | `/api/exams/{exam_id}/materials/{material_id}/suggest` | Estimated tasks from readable text |
| PUT | `/api/exams/{exam_id}/tasks` | Replace the checklist |
| POST | `/api/exams/{exam_id}/tasks` | Add one task. Minutes must be 1–300. |

Note bodies are returned to the dashboard. They are not copied into calendar descriptions.

## Canvas, hours, calendars, model

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/canvas/candidates` | Live Canvas when credentials exist, otherwise the fixture |
| GET | `/api/canvas/files` | Live files when course credentials exist, otherwise sample files |
| GET/PUT | `/api/hours` | Weekly hours, horizon 1–14, optional one-off dates |
| GET/PUT | `/api/calendars` | Destination calendar plus optional availability calendars |
| GET | `/api/model?name=` | `balanced`, `exam_focus`, or `stress_sensitive` |
| POST | `/api/model/explain` | `exam_id`, optional model and utility weights |

## Planning

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/api/plan/preview` | Requires `exam_ids`. Does not write Google events. |
| POST | `/api/plan/compare` | Same inputs as preview. `"wrote": false` |
| POST | `/api/plan/commit` | Requires a preview. Optional `block_ids` and `replacements`. Rechecks each slot. |
| POST | `/api/demo/scenario` | Replaces the library with the two-exam blocked-morning demo |
| POST | `/api/demo/occupy` | Adds a personal local event on a proposed slot |

Commit statuses include `scheduled`, `unchanged`, `rest`, `conflict`, and `retry`. A conflict returns alternative open times and leaves personal events in place.

## Error examples

```json
{"detail": "Select at least one exam."}
```

```json
{"detail": "Unknown timezone."}
```

```json
{"detail": "Each upload must be 8 MB or smaller."}
```
