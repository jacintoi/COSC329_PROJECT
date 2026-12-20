# Security

## Supported use

This is a local single-user planner. The dashboard API has no authentication. Run it on localhost or inside a trusted Docker host.

## Secrets

- Copy `.env.example` to `.env`. Never commit `.env`.
- Keep Google OAuth client JSON and token files outside the repository.
- Canvas tokens belong in `CANVAS_API_TOKEN` only.
- The dashboard status endpoint reports whether a Google secret is loaded. It never returns the secret.
- CLI and API error paths redact bearer tokens and Google access tokens.

## Calendar writes

Google writes happen only in CLI `--apply` or dashboard commit, and only for events tagged with the app's private extended properties. Personal events are not moved or deleted.

## Reporting a vulnerability

Use GitHub private vulnerability reporting if it is enabled on the repository. Otherwise contact the repository owner privately. Do not open a public issue that includes tokens, calendar ids, or student data.

Include the affected command or endpoint, the impact, and a reproduction that does not use production credentials.
