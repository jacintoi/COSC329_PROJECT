# Changelog

## 1.0.0 - 2026-12-19

### Added

- Bayesian exam planner with CLI demo, Canvas fixture import, and Google Calendar apply mode.
- React dashboard for multi-exam import, materials, weekly hours, model comparison, and local or Google scheduling.
- Automated unit, integration, end-to-end, regression, and security tests.
- Project documentation, GitHub Actions CI, and contribution templates.

### Fixed

- Dashboard uploads now reject missing exams, oversized files, and unsafe path segments.
- Invalid weekly hours, unknown timezones, and unknown model names return client errors instead of server failures.
- A planning horizon of `0` now clamps to 1 day instead of falling back to 7.

### Security

- Tests isolate credential environment variables and no longer embed a real Google client id.
- API error responses redact bearer tokens.
