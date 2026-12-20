# Architecture

The study planner is a local single-user application. A Python package owns inference, scheduling, and integrations. A React dashboard talks to a FastAPI process. There is no shared production database.

## Components

| Component | Role |
| --- | --- |
| `study_planner.bayes` | Ten-variable network, CPT tables, variable elimination, expected utility |
| `study_planner.decision` | Highest feasible expected utility, with rest then light then intensive as the tie-break |
| `study_planner.schedule` | Timezone-aware study window and free-slot search |
| `study_planner.planner` | One exam: evidence, inference, feasibility, calendar operation |
| `study_planner.batch` / `search` | Several exams, weekly hours, later-day search, conflict alternatives |
| `study_planner.library` | Saved exams, materials, tasks, and the local calendar in `data/library.json` |
| `study_planner.canvas` | Canvas assignments, quizzes, and files |
| `study_planner.gcal` / `google_auth` | Google free/busy, app-owned events, and OAuth |
| `study_planner.server` | Dashboard API |
| `web/` | React dashboard |

## Data flow

```mermaid
sequenceDiagram
  participant User
  participant UI as React dashboard
  participant API as FastAPI
  participant Lib as Library
  participant Plan as Planner
  participant Cal as Calendar store

  User->>UI: Import exams and generate preview
  UI->>API: POST /api/plan/preview
  API->>Lib: Load selected exams
  API->>Plan: Score each exam in start-time order
  Plan->>Cal: Read busy intervals
  Plan-->>API: Proposed blocks
  API-->>UI: Preview only
  User->>UI: Confirm selected blocks
  UI->>API: POST /api/plan/commit
  API->>Cal: Recheck slot, then write app-owned events
```

## Decision network

```mermaid
flowchart TD
  Difficulty1 --> Mastery1
  Difficulty2 --> Mastery2
  Difficulty3 --> Mastery3
  Mastery1 --> Outcome
  Mastery2 --> Outcome
  Mastery3 --> Outcome
  DaysToExam --> Outcome
  CurrentStress --> Outcome
  Action --> Outcome
```

`Action` is set as evidence for each candidate. The planner does not marginalize over actions. Rest is always feasible. Intensive study needs one contiguous 5-hour block. Light review needs one contiguous 1-hour block.

## Calendar ownership

App events store private extended properties `studyPlannerApp`, `studyPlannerExam`, `studyPlannerLocalDate`, and `studyPlannerAction`. A rerun updates that event or leaves it unchanged. Rest deletes only those blocks. Personal events, another exam's blocks, and the next local day's blocks stay.

Availability uses Google `freeBusy`. Because free/busy merges opaque events, the planner also lists events and adds back every event that is not this exam's app block for the planning day.

## Persistence

```mermaid
erDiagram
  LIBRARY ||--o{ EXAM : stores
  EXAM ||--o{ MATERIAL : has
  EXAM ||--o{ TASK : has
  LIBRARY ||--o{ EVENT : local_calendar
  EXAM {
    string id
    string exam_key
    datetime exam_start
    string stress
  }
  MATERIAL {
    string kind
    string title
    bool readable
  }
  TASK {
    string concept
    int minutes
    bool done
  }
```

`data/library.json` is created at runtime and gitignored. Uploaded files go under `data/uploads/`. Tokens stay outside the repository.

## Runtime modes

| Mode | Calendar | Writes |
| --- | --- | --- |
| CLI demo / fixture dry run | In-memory fixture | Fixture only |
| Dashboard without Google | `data/library.json` | Local events |
| Dashboard or CLI with Google credentials | Designated Google calendar | App-owned events after a slot recheck |
