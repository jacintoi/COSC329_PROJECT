## Summary

-

## Checks

- [ ] `pytest --cov=study_planner --cov-fail-under=80`
- [ ] `ruff check study_planner tests`
- [ ] `ruff format --check study_planner tests`
- [ ] `mypy study_planner`
- [ ] `cd web && npm test && npm run build`
- [ ] No secrets, `.env`, token files, or `data/` contents are included
