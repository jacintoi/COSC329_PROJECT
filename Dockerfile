FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY study_planner ./study_planner
COPY fixtures ./fixtures
COPY examples ./examples
COPY README.md .
COPY --from=web /web/dist ./web/dist
ENV STUDY_PLANNER_WEB_DIST=/app/web/dist
EXPOSE 8080
CMD ["uvicorn", "study_planner.server:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
