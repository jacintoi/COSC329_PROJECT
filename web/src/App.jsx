import { useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { ComparePanel, HoursEditor, ModelPanel } from "./panels.jsx";

const EMPTY_MANUAL = {
  course: "",
  exam_name: "",
  exam_date: "",
  start_time: "",
  timezone: "America/Vancouver",
  duration_minutes: "",
  location: "",
  source: "manual",
};

function clockBody(planningTime, timezone, studyHours) {
  return { now: planningTime, timezone, study_hours: studyHours };
}

export default function App() {
  const [timezone, setTimezone] = useState("America/Vancouver");
  const [planningTime, setPlanningTime] = useState("2026-12-11T09:00");
  const [studyHours, setStudyHours] = useState("09:00-22:00");
  const [csvText, setCsvText] = useState("");
  const [manual, setManual] = useState(EMPTY_MANUAL);
  const [importRows, setImportRows] = useState([]);
  const [exams, setExams] = useState([]);
  const [selected, setSelected] = useState([]);
  const [openId, setOpenId] = useState("");
  const [blocks, setBlocks] = useState([]);
  const [chosenBlocks, setChosenBlocks] = useState([]);
  const [results, setResults] = useState([]);
  const [calendarMode, setCalendarMode] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [tab, setTab] = useState("schedule");
  const [model, setModel] = useState("balanced");
  const [successReward, setSuccessReward] = useState(100);
  const [stressPenalty, setStressPenalty] = useState(40);
  const [hours, setHours] = useState(null);
  const [calendars, setCalendars] = useState(null);
  const [comparisons, setComparisons] = useState([]);

  const openExam = exams.find((exam) => exam.id === openId) || null;
  const explainedExam = exams.find((exam) => exam.id === selected[0]) || openExam;
  const explainedBlock = blocks.find((block) => block.exam_id === explainedExam?.id) || null;
  const settings = useMemo(() => clockBody(planningTime, timezone, studyHours), [planningTime, timezone, studyHours]);

  function planBody(examIds, modelName = model, reward = successReward, penalty = stressPenalty) {
    return {
      ...settings,
      exam_ids: examIds,
      model: modelName,
      success_reward: Number(reward),
      stress_penalty: Number(penalty),
      weekly_hours: hours,
    };
  }

  async function refresh(keepId = openId) {
    const payload = await api.exams(planningTime, timezone);
    setExams(payload.exams);
    if (keepId && payload.exams.some((exam) => exam.id === keepId)) setOpenId(keepId);
  }

  useEffect(() => {
    refresh().catch((exc) => setError(exc.message));
  }, [planningTime, timezone]);

  useEffect(() => {
    api.hours().then(setHours).catch((exc) => setError(exc.message));
    api.calendars().then(setCalendars).catch((exc) => setError(exc.message));
    const flag = new URLSearchParams(window.location.search).get("google");
    if (!flag) return;
    if (flag === "connected") setMessage("Google Calendar is connected. No events were changed.");
    if (flag === "denied") setError("Google sign-in was cancelled. No events were changed.");
    if (flag === "error") setError("Google sign-in did not finish. Start Connect Google Calendar again. No events were changed.");
    window.history.replaceState({}, "", window.location.pathname);
  }, []);

  async function run(action) {
    setError("");
    setMessage("");
    try {
      await action();
    } catch (exc) {
      setError(exc.message);
    }
  }

  function rememberPreview(payload, note) {
    setBlocks(payload.blocks);
    setChosenBlocks(payload.blocks.map((block) => block.id));
    setCalendarMode(payload.calendar_mode);
    setResults([]);
    setMessage(note);
  }

  async function refreshPreview(nextModel = model, reward = successReward, penalty = stressPenalty) {
    if (!selected.length || !hours) return;
    const payload = await api.previewPlan(planBody(selected, nextModel, reward, penalty));
    rememberPreview(payload, "Preview updated. Nothing was written to the calendar.");
  }

  async function changeModel(next) {
    setModel(next);
    if (!selected.length || !hours) return;
    await run(() => refreshPreview(next));
  }

  async function resetWeights() {
    setSuccessReward(100);
    setStressPenalty(40);
    if (!selected.length || !hours) return;
    await run(() => refreshPreview(model, 100, 40));
  }

  async function toggleCalendar(calendar) {
    if (!calendars || calendar.destination) return;
    const ids = calendars.calendars
      .filter((item) => !item.destination && item.selected && item.id !== calendar.id)
      .map((item) => item.id);
    if (!calendar.selected) ids.push(calendar.id);
    setCalendars(await api.saveCalendars(ids));
  }

  return (
    <div className="app">
      <header>
        <h1>Study planner</h1>
        <p>
          Import several exams, attach what you can read, and preview study blocks that do not overlap.
          The Bayesian model tab uses the same network that scores the plan. Switching models refreshes the preview and does not write to the calendar.
        </p>
      </header>
      <nav className="tabs">
        <button type="button" className={tab === "schedule" ? "" : "secondary"} onClick={() => setTab("schedule")}>Schedule</button>
        <button type="button" className={tab === "model" ? "" : "secondary"} onClick={() => setTab("model")}>Bayesian model</button>
        <button type="button" className={tab === "compare" ? "" : "secondary"} onClick={() => setTab("compare")}>Compare models</button>
      </nav>
      <section>
        <h2>Planning clock</h2>
        <div className="row">
          <label>Planning time<input type="datetime-local" value={planningTime} onChange={(event) => setPlanningTime(event.target.value)} /></label>
          <label>Timezone<input value={timezone} onChange={(event) => setTimezone(event.target.value)} /></label>
          <label>Model
            <select value={model} onChange={(event) => changeModel(event.target.value)}>
              <option value="balanced">Balanced</option>
              <option value="exam_focus">Exam Focus</option>
              <option value="stress_sensitive">Stress-Sensitive</option>
            </select>
          </label>
          <label>Exam-success reward
            <input type="number" value={successReward} onChange={(event) => setSuccessReward(event.target.value)} onBlur={(event) => run(() => refreshPreview(model, event.target.value, stressPenalty))} />
          </label>
          <label>Stress penalty
            <input type="number" value={stressPenalty} onChange={(event) => setStressPenalty(event.target.value)} onBlur={(event) => run(() => refreshPreview(model, successReward, event.target.value))} />
          </label>
          <button type="button" className="secondary" onClick={() => resetWeights()}>Reset weights</button>
        </div>
        <HoursEditor
          hours={hours}
          setHours={setHours}
          calendars={calendars}
          onToggleCalendar={toggleCalendar}
          run={run}
        />
      </section>
      {error && <p className="error">{error}</p>}
      {message && <p className="ok">{message}</p>}
      {tab === "model" && (
        <ModelPanel
          model={model}
          reward={successReward}
          penalty={stressPenalty}
          exam={explainedExam}
          block={explainedBlock}
          planningTime={planningTime}
          run={run}
        />
      )}
      {tab === "compare" && (
        <ComparePanel
          models={comparisons}
          canCompare={selected.length > 0 && Boolean(hours)}
          run={run}
          onCompare={async () => {
            if (hours) await api.saveHours(hours);
            const payload = await api.comparePlan(planBody(selected));
            setComparisons(payload.models);
            setMessage("Comparison refreshed. Nothing was written to the calendar.");
          }}
        />
      )}
      {tab === "schedule" && (
      <>
      <div className="grid">
        <ImportPanel
          csvText={csvText}
          setCsvText={setCsvText}
          manual={manual}
          setManual={setManual}
          timezone={timezone}
          rows={importRows}
          setRows={setImportRows}
          settings={settings}
          onSaved={async (count) => {
            await refresh();
            setMessage(`Saved ${count} exam${count === 1 ? "" : "s"}.`);
          }}
          run={run}
        />
        <ExamList
          exams={exams}
          selected={selected}
          setSelected={setSelected}
          openId={openId}
          setOpenId={setOpenId}
          onDelete={(id) => run(async () => { await api.deleteExam(id); if (openId === id) setOpenId(""); await refresh(""); })}
        />
      </div>
      {openExam && (
        <ExamDetail
          exam={openExam}
          run={run}
          onChange={async (next) => {
            setExams((current) => current.map((item) => (item.id === next.id ? next : item)));
          }}
        />
      )}
      <PlanPanel
        selected={selected}
        exams={exams}
        settings={settings}
        blocks={blocks}
        chosenBlocks={chosenBlocks}
        setChosenBlocks={setChosenBlocks}
        results={results}
        calendarMode={calendarMode}
        run={run}
        onPreview={async () => {
          if (hours) await api.saveHours(hours);
          const payload = await api.previewPlan(planBody(selected));
          rememberPreview(payload, "Preview ready. Nothing has been written yet.");
        }}
        onCommit={async (ids, replacements) => {
          const payload = await api.commitPlan({ ...planBody(selected), block_ids: ids, replacements: replacements || {} });
          setResults(payload.results);
          setCalendarMode(payload.calendar_mode);
          if (replacements) {
            setBlocks((current) => current.map((block) => {
              const result = payload.results.find((item) => item.id === block.id);
              const replacement = replacements[block.id];
              if (replacement && result && result.status !== "conflict" && result.status !== "retry") {
                return { ...block, ...replacement };
              }
              return block;
            }));
          }
          const conflicts = payload.results.filter((item) => item.status === "conflict").length;
          const retry = payload.results.filter((item) => item.status === "retry").length;
          if (conflicts) setMessage("A chosen time is no longer free. Pick one of the open alternatives. Existing personal events were left in place.");
          else if (retry) setMessage(`${retry} block${retry === 1 ? "" : "s"} could not be written. Retry that block.`);
          else setMessage(payload.calendar_mode === "google" ? "Google confirmed the selected blocks." : "Selected blocks were saved in the local calendar.");
        }}
        onDemo={async () => {
          const payload = await api.demoScenario();
          setHours(payload.hours);
          setTimezone(payload.timezone);
          setPlanningTime(payload.now.slice(0, 16));
          setExams(payload.exams);
          setSelected(payload.exam_ids);
          setOpenId(payload.exam_ids[0] || "");
          setBlocks([]);
          setResults([]);
          setMessage("Loaded the two-exam demo. Friday morning is already busy, so generate the plan to see the next free block.");
        }}
        onOccupy={async () => {
          const block = blocks.find((item) => item.slot_start);
          if (!block) return;
          await api.occupySlot({
            slot_start: block.slot_start,
            slot_end: block.slot_end,
            timezone,
            summary: "Personal event",
            event_id: "new-conflict",
          });
          setMessage("A personal event now occupies the first proposed time. Add it again to see the conflict. That personal event will not be moved.");
        }}
      />
      </>
      )}
    </div>
  );
}

function ImportPanel({ csvText, setCsvText, manual, setManual, timezone, rows, setRows, settings, onSaved, run }) {
  async function preview(body) {
    const payload = await api.previewImport({ ...body, timezone });
    setRows(payload.rows);
  }

  return (
    <section>
      <h2>Import exams</h2>
      <div className="row">
        <a className="secondary" href="/api/template.csv">Download CSV template</a>
        <label className="file-button">
          Upload CSV
          <input
            type="file"
            accept=".csv,text/csv"
            hidden
            onChange={async (event) => {
              const file = event.target.files?.[0];
              if (!file) return;
              const text = await file.text();
              setCsvText(text);
              await run(() => preview({ csv: text }));
            }}
          />
        </label>
      </div>
      <label>
        Or paste CSV
        <textarea rows={5} value={csvText} onChange={(event) => setCsvText(event.target.value)} />
      </label>
      <div className="row">
        <button type="button" onClick={() => run(() => preview({ csv: csvText }))} disabled={!csvText.trim()}>Preview pasted CSV</button>
        <button type="button" className="secondary" onClick={() => run(async () => {
          const payload = await api.canvasCandidates(settings.now, settings.timezone);
          setRows(payload.rows);
          setCsvText("");
        })}>Load Canvas exams</button>
      </div>
      <h3>Add one exam</h3>
      <div className="stack">
        <div className="row">
          <label>Course<input value={manual.course} onChange={(event) => setManual({ ...manual, course: event.target.value })} /></label>
          <label>Exam name<input value={manual.exam_name} onChange={(event) => setManual({ ...manual, exam_name: event.target.value })} /></label>
        </div>
        <div className="row">
          <label>Date<input value={manual.exam_date} placeholder="2026-12-15" onChange={(event) => setManual({ ...manual, exam_date: event.target.value })} /></label>
          <label>Start time<input value={manual.start_time} placeholder="19:00" onChange={(event) => setManual({ ...manual, start_time: event.target.value })} /></label>
          <label>Duration minutes<input value={manual.duration_minutes} onChange={(event) => setManual({ ...manual, duration_minutes: event.target.value })} /></label>
        </div>
        <label>Location<input value={manual.location} onChange={(event) => setManual({ ...manual, location: event.target.value })} /></label>
        <button type="button" onClick={() => run(() => preview({ rows: [...rows, { ...manual, timezone }] }))}>Add to preview</button>
      </div>
      {rows.length > 0 && (
        <PreviewTable
          rows={rows}
          setRows={setRows}
          onSave={() => run(async () => {
            const payload = await api.saveImport({ rows, ...settings });
            setRows(payload.skipped);
            await onSaved(payload.saved.length);
          })}
        />
      )}
    </section>
  );
}

function PreviewTable({ rows, setRows, onSave }) {
  function edit(index, patch) {
    setRows(rows.map((row, rowIndex) => (rowIndex === index ? { ...row, ...patch } : row)));
  }
  const validCount = rows.filter((row) => row.valid && !row.skip).length;
  return (
    <div>
      <h3>Import preview</h3>
      <p className="muted">Fix a row and preview again, or skip it. Save writes the valid rows together.</p>
      <table>
        <thead>
          <tr>
            <th>Skip</th><th>Course</th><th>Exam</th><th>Date</th><th>Time</th><th>Flags</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={`${row.exam_name}-${index}`}>
              <td><input type="checkbox" checked={Boolean(row.skip)} onChange={(event) => edit(index, { skip: event.target.checked })} aria-label={`Skip row ${index + 1}`} /></td>
              <td><input aria-label={`Course ${index + 1}`} value={row.course} onChange={(event) => edit(index, { course: event.target.value })} /></td>
              <td><input aria-label={`Exam ${index + 1}`} value={row.exam_name} onChange={(event) => edit(index, { exam_name: event.target.value })} /></td>
              <td><input aria-label={`Date ${index + 1}`} value={row.exam_date} onChange={(event) => edit(index, { exam_date: event.target.value })} /></td>
              <td><input aria-label={`Time ${index + 1}`} value={row.start_time} onChange={(event) => edit(index, { start_time: event.target.value })} /></td>
              <td className="flag">
                {row.errors.length === 0 ? <span className="ok">Ready</span> : row.errors.join(" ")}
                <div className="muted">{row.location}</div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button type="button" onClick={onSave}>{`Save ${validCount} valid ${validCount === 1 ? "exam" : "exams"}`}</button>
    </div>
  );
}

function ExamList({ exams, selected, setSelected, openId, setOpenId, onDelete }) {
  return (
    <section>
      <h2>Upcoming exams</h2>
      {exams.length === 0 && <p className="muted">No exams yet. Import a CSV, pick Canvas exams, or add one manually.</p>}
      {exams.map((exam) => (
        <div className="exam" key={exam.id}>
          <input
            type="checkbox"
            aria-label={`Select ${exam.course}`}
            checked={selected.includes(exam.id)}
            onChange={(event) => {
              setSelected(event.target.checked ? [...selected, exam.id] : selected.filter((id) => id !== exam.id));
            }}
          />
          <div>
            <strong>{exam.course}</strong> {exam.exam_name}
            <div className="muted">
              {exam.local_exam_time} · {exam.days_label === "past" ? "past" : `${exam.days_label} day${exam.days_remaining === 1 ? "" : "s"} remaining`} · {exam.planning_status}
            </div>
            <div className="muted">{exam.remaining_minutes} min of checklist time still open</div>
          </div>
          <div>
            <button type="button" className="link" onClick={() => setOpenId(exam.id)}>{openId === exam.id ? "Open" : "Edit"}</button>
            <button type="button" className="link" onClick={() => onDelete(exam.id)}>Remove</button>
          </div>
        </div>
      ))}
    </section>
  );
}

function ExamDetail({ exam, run, onChange }) {
  const [concepts, setConcepts] = useState(exam.concepts);
  const [stress, setStress] = useState(exam.stress);
  const [tasks, setTasks] = useState(exam.tasks);
  const [assigned, setAssigned] = useState([exam.concepts[0]?.name].filter(Boolean));
  const [url, setUrl] = useState("");
  const [urlTitle, setUrlTitle] = useState("");
  const [noteTitle, setNoteTitle] = useState("Notes");
  const [noteText, setNoteText] = useState("");
  const [pageHint, setPageHint] = useState("");
  const [manualTask, setManualTask] = useState({ concept: exam.concepts[0]?.name || "", task: "", source: "", minutes: 30 });
  const [canvasFiles, setCanvasFiles] = useState([]);
  const [pickedFiles, setPickedFiles] = useState([]);

  useEffect(() => {
    setConcepts(exam.concepts);
    setStress(exam.stress);
    setTasks(exam.tasks);
    setAssigned((current) => current.filter((name) => exam.concepts.some((concept) => concept.name === name)).length
      ? current.filter((name) => exam.concepts.some((concept) => concept.name === name))
      : [exam.concepts[0]?.name].filter(Boolean));
  }, [exam.id, exam.tasks, exam.concepts, exam.stress]);

  function toggleConcept(name) {
    setAssigned((current) => (current.includes(name) ? current.filter((item) => item !== name) : [...current, name]));
  }

  return (
    <section>
      <h2>{exam.course}: {exam.exam_name}</h2>
      <p className="muted">{exam.location || "No location"} · {exam.remaining_minutes} min still on the checklist</p>
      <div className="stack">
        {concepts.map((concept, index) => (
          <div className="row" key={index}>
            <label>Concept {index + 1}<input value={concept.name} onChange={(event) => setConcepts(concepts.map((item, itemIndex) => itemIndex === index ? { ...item, name: event.target.value } : item))} /></label>
            <label>Difficulty
              <select value={concept.difficulty} onChange={(event) => setConcepts(concepts.map((item, itemIndex) => itemIndex === index ? { ...item, difficulty: event.target.value } : item))}>
                <option value="easy">easy</option>
                <option value="hard">hard</option>
              </select>
            </label>
            <label>Mastery evidence
              <input value={concept.mastery || ""} placeholder="blank, low, high, practice:80, self:4" onChange={(event) => setConcepts(concepts.map((item, itemIndex) => itemIndex === index ? { ...item, mastery: event.target.value } : item))} />
            </label>
          </div>
        ))}
        <label>Current stress
          <input value={stress} onChange={(event) => setStress(event.target.value)} />
        </label>
        <button type="button" onClick={() => run(async () => onChange(await api.updateExam(exam.id, { concepts, stress })))}>Save concepts and stress</button>
      </div>
      <h3>Materials</h3>
      <div className="checks">
        {exam.concepts.map((concept) => (
          <label key={concept.name}>
            <input type="checkbox" checked={assigned.includes(concept.name)} onChange={() => toggleConcept(concept.name)} /> {concept.name}
          </label>
        ))}
      </div>
      <div className="row">
        <label className="file-button">
          Upload PDFs or text
          <input
            hidden
            type="file"
            multiple
            accept=".pdf,.txt,.md,text/plain,application/pdf"
            onChange={(event) => run(async () => {
              const form = new FormData();
              form.set("concepts", assigned.join(","));
              form.set("page_hint", pageHint);
              for (const file of event.target.files || []) form.append("files", file);
              onChange(await api.uploadFiles(exam.id, form));
            })}
          />
        </label>
        <label>Page hint<input value={pageHint} placeholder="pp. 4–7" onChange={(event) => setPageHint(event.target.value)} /></label>
      </div>
      <div className="row">
        <label>Link title<input value={urlTitle} onChange={(event) => setUrlTitle(event.target.value)} /></label>
        <label>URL<input value={url} onChange={(event) => setUrl(event.target.value)} /></label>
        <button type="button" onClick={() => run(async () => onChange(await api.addMaterial(exam.id, { kind: "url", title: urlTitle || url, url, concept_names: assigned })))}>Add URL</button>
      </div>
      <label>Pasted notes
        <textarea rows={4} value={noteText} onChange={(event) => setNoteText(event.target.value)} />
      </label>
      <div className="row">
        <label>Note title<input value={noteTitle} onChange={(event) => setNoteTitle(event.target.value)} /></label>
        <button type="button" onClick={() => run(async () => {
          onChange(await api.addMaterial(exam.id, { kind: "note", title: noteTitle, text: noteText, concept_names: assigned, page_hint: pageHint }));
          setNoteText("");
        })}>Add notes</button>
        <button type="button" className="secondary" onClick={() => run(async () => {
          const payload = await api.canvasFiles();
          setCanvasFiles(payload.files);
        })}>Load Canvas materials</button>
      </div>
      {canvasFiles.length > 0 && (
        <div className="stack">
          {canvasFiles.map((file) => (
            <label key={file.id}>
              <input
                type="checkbox"
                checked={pickedFiles.includes(file.id)}
                onChange={(event) => setPickedFiles(event.target.checked ? [...pickedFiles, file.id] : pickedFiles.filter((id) => id !== file.id))}
              /> {file.title}
            </label>
          ))}
          <button type="button" onClick={() => run(async () => {
            let latest = exam;
            for (const file of canvasFiles.filter((item) => pickedFiles.includes(item.id))) {
              latest = await api.addMaterial(exam.id, {
                kind: "canvas",
                title: file.title,
                url: file.url,
                text: file.text || "",
                concept_names: assigned,
              });
            }
            onChange(latest);
          })}>Attach selected Canvas materials</button>
        </div>
      )}
      <ul>
        {exam.materials.map((material) => (
          <li key={material.id}>
            <strong>{material.title}</strong> · {material.kind} · {material.concept_names.join(", ")}
            {material.readable ? " · readable" : material.kind === "url" ? " · link" : " · no accessible text"}
            {material.note && <div className="flag">{material.note}</div>}
            {material.readable && (
              <button type="button" className="link" onClick={() => run(async () => onChange(await api.suggest(exam.id, material.id)))}>Suggest tasks</button>
            )}
          </li>
        ))}
      </ul>
      <h3>Checklist</h3>
      <p className="muted">Suggested minutes are estimates. Change them before you schedule. Unfinished tasks stay here for a later block.</p>
      {tasks.map((task, index) => (
        <div className="task-row" key={task.id}>
          <input type="checkbox" checked={task.done} aria-label={`Done ${task.task}`} onChange={(event) => setTasks(tasks.map((item, itemIndex) => itemIndex === index ? { ...item, done: event.target.checked } : item))} />
          <input aria-label={`Task ${index + 1}`} value={task.task} onChange={(event) => setTasks(tasks.map((item, itemIndex) => itemIndex === index ? { ...item, task: event.target.value } : item))} />
          <input aria-label={`Source ${index + 1}`} value={task.source} onChange={(event) => setTasks(tasks.map((item, itemIndex) => itemIndex === index ? { ...item, source: event.target.value } : item))} />
          <span>{task.concept}</span>
          <input
            aria-label={`Minutes ${index + 1}`}
            type="number"
            value={task.minutes}
            onChange={(event) => setTasks(tasks.map((item, itemIndex) => itemIndex === index ? { ...item, minutes: Number(event.target.value), minutes_source: "user" } : item))}
          />
          {task.minutes_source === "estimate" ? <span className="estimate">Estimate</span> : <span className="badge">Your time</span>}
          <p className="muted">{task.line}</p>
        </div>
      ))}
      <button type="button" onClick={() => run(async () => onChange(await api.saveTasks(exam.id, tasks)))}>Save checklist</button>
      <h3>Manual task</h3>
      <div className="row">
        <label>Concept
          <select value={manualTask.concept} onChange={(event) => setManualTask({ ...manualTask, concept: event.target.value })}>
            {exam.concepts.map((concept) => <option key={concept.name}>{concept.name}</option>)}
          </select>
        </label>
        <label>Task<input value={manualTask.task} onChange={(event) => setManualTask({ ...manualTask, task: event.target.value })} /></label>
        <label>Source and pages<input value={manualTask.source} onChange={(event) => setManualTask({ ...manualTask, source: event.target.value })} /></label>
        <label>Minutes<input type="number" value={manualTask.minutes} onChange={(event) => setManualTask({ ...manualTask, minutes: Number(event.target.value) })} /></label>
      </div>
      <button type="button" onClick={() => run(async () => onChange(await api.addTask(exam.id, { ...manualTask, minutes_source: "user" })))}>Add task</button>
    </section>
  );
}

function PlanPanel({ selected, exams, blocks, chosenBlocks, setChosenBlocks, results, calendarMode, run, onPreview, onCommit, onDemo, onOccupy }) {
  const names = exams.filter((exam) => selected.includes(exam.id)).map((exam) => exam.course);
  return (
    <section>
      <h2>Proposed schedule</h2>
      <p className="muted">
        Selected: {names.length ? names.join(", ") : "none"}. Earlier exams take a slot first. A five-hour block has to fit as one continuous session, and it has to finish before the exam starts.
        {calendarMode === "google" ? " Add to Google Calendar writes through the Calendar API after checking the time again." : " Google is not connected, so confirmed blocks stay in the local calendar."}
      </p>
      <div className="row">
        <button type="button" className="secondary" onClick={() => run(onDemo)}>Load two-exam demo</button>
        <button type="button" disabled={selected.length === 0} onClick={() => run(onPreview)}>Generate plan</button>
        <button type="button" className="secondary" disabled={blocks.length === 0} onClick={() => run(onOccupy)}>Block the first proposed time</button>
      </div>
      {blocks.map((block) => (
        <article className="card" key={block.id}>
          <label>
            <input
              type="checkbox"
              checked={chosenBlocks.includes(block.id)}
              onChange={(event) => setChosenBlocks(event.target.checked ? [...chosenBlocks, block.id] : chosenBlocks.filter((id) => id !== block.id))}
            /> {block.course} · {block.exam_name}
          </label>
          <p>
            <strong>{block.action_label}</strong> · {block.local_date} · {block.slot_label}
            {" "}· P(pass) {block.p_success} · P(high stress) {block.p_high_stress}
            {" "}· EU intensive {block.utilities.intensive}, light {block.utilities.light}, rest {block.utilities.rest}
          </p>
          <p>{block.packed_minutes} of {block.duration_minutes} minutes filled · {block.future_minutes} minutes left for a later block</p>
          {block.calendar_limited && <p className="deferral">{block.selected_day_note}</p>}
          {block.deferral && <p className="deferral">{block.deferral}</p>}
          <ul className="agenda">
            {(block.agenda || []).map((item) => (
              <li key={item.task_id}>{item.start.slice(11, 16)}–{item.end.slice(11, 16)} · {item.line}{item.minutes_source === "estimate" ? " · estimate" : ""}</li>
            ))}
          </ul>
          {block.resource_text && <p className="muted">{block.resource_text}</p>}
          {(block.agenda || []).length === 0 && <p className="muted">No checklist items fit this block. Unfinished tasks stay on the exam.</p>}
        </article>
      ))}
      {blocks.length > 0 && (
        <div className="row">
          <button type="button" onClick={() => run(() => onCommit(chosenBlocks))}>Add to Google Calendar</button>
          <button type="button" className="secondary" onClick={() => run(() => onCommit(blocks.map((block) => block.id)))}>Add every proposed block</button>
        </div>
      )}
      {results.length > 0 && (
        <div>
          <h3>Calendar results</h3>
          <ul>
            {results.map((result) => (
              <li key={result.id} className={result.status === "retry" || result.status === "conflict" ? "flag" : "ok"}>
                {result.exam_name}: {result.status}{result.event_id ? ` · ${result.event_id}` : ""} · {result.detail}
                {result.html_link && <> · <a href={result.html_link}>Open the Google Calendar event</a></>}
                {!result.html_link && result.event_id && result.status !== "conflict" && <span> · Saved in the local calendar as {result.event_id}.</span>}
                {(result.alternatives || []).length > 0 && (
                  <ul>
                    {result.alternatives.map((alternative) => (
                      <li key={`${alternative.local_date}-${alternative.action}-${alternative.slot_start}`}>
                        {alternative.local_date} · {alternative.action_label} · {alternative.slot_label} · EU {alternative.expected_utility}
                        <button type="button" className="secondary" onClick={() => run(() => onCommit([result.id], { [result.id]: alternative }))}>Use this time</button>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
