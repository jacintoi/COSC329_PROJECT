# Contributing

## Setup

Follow [docs/INSTALLATION.md](docs/INSTALLATION.md). Install both `requirements-dev.txt` and `web` dependencies.

## Development workflow

1. Create a branch from `main`.
2. Keep changes focused. Preserve existing planner behavior unless the change is an intentional fix.
3. Add or update tests for the behavior you change.
4. Run the quality gates in [docs/TESTING.md](docs/TESTING.md).
5. Open a pull request with the repository template.

## Commit messages

Use Conventional Commits:

- `feat:` new application behavior
- `fix:` bug fix
- `test:` tests only
- `docs:` documentation
- `ci:` GitHub Actions or repository automation
- `refactor:` internal change without behavior change
- `chore:` tooling or maintenance

## Tests

- Follow Arrange–Act–Assert.
- Mock Canvas and Google. Do not use real tokens in tests.
- Keep tests independent of `data/library.json` and a developer `.env`.

## Pull requests

- Describe the user-visible change and the checks you ran.
- Do not commit `.env`, token files, `data/`, `web/dist/`, or virtualenvs.
- Wait for CI to pass before merge.

## Code style

- Python is formatted and linted with Ruff. Types are checked with mypy.
- Keep secrets on the backend. Do not add `VITE_` credential variables.
