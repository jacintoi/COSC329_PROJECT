# Deployment

This application is designed as a local or single-user service. It has no built-in authentication. Do not publish the dashboard API on a public host without adding access control.

## Local production build

```powershell
cd web
npm ci
npm run build
cd ..
$env:STUDY_PLANNER_WEB_DIST = (Resolve-Path web\dist)
.\.venv\Scripts\python.exe -m uvicorn study_planner.server:app --host 127.0.0.1 --port 8080
```

Open http://127.0.0.1:8080.

## Docker Compose

```powershell
copy .env.example .env
docker compose up --build
```

- Image build installs frontend dependencies with `npm ci` and copies `web/dist` into the Python image.
- Runtime environment comes from Compose, not from image build arguments.
- Google tokens persist on the `study-planner-google` volume at `/var/study-planner/google_token.json`.
- The container listens on `0.0.0.0:8080`. Bind or firewall that port as needed.

## Runtime configuration

Set secrets in the host environment or `.env`. Do not bake `GOOGLE_CLIENT_SECRET` or `CANVAS_API_TOKEN` into the image.

Google browser OAuth requires the authorized redirect URI `http://localhost:8080/api/auth/google/callback`.

## Health check

```powershell
curl http://127.0.0.1:8080/api/health
```

Expected body: `{"ok":true}`.

## Rollback

Stop the process or `docker compose down`. Local exam data remains in `data/library.json` unless you delete that gitignored directory. Google events created by the app can be removed by planning rest for that exam, or by deleting events that carry the app's private extended properties.
