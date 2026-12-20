import { useEffect, useState } from "react";
import { api } from "./api.js";

const POSITIONS = {
  Difficulty1: [40, 24],
  Difficulty2: [210, 24],
  Difficulty3: [380, 24],
  DaysToExam: [580, 24],
  CurrentStress: [760, 24],
  Action: [940, 150],
  Mastery1: [40, 168],
  Mastery2: [210, 168],
  Mastery3: [380, 168],
  Outcome: [580, 300],
};

const ROLE_LABELS = {
  observed: "Observed input",
  inferred: "Inferred mastery",
  action: "Action being evaluated",
  outcome: "Outcome being queried",
};

const WEEKDAYS = [
  ["mon", "Monday"],
  ["tue", "Tuesday"],
  ["wed", "Wednesday"],
  ["thu", "Thursday"],
  ["fri", "Friday"],
  ["sat", "Saturday"],
  ["sun", "Sunday"],
];

export function HoursEditor({ hours, setHours, calendars, onToggleCalendar, run }) {
  if (!hours) return <p className="muted">Loading weekly hours.</p>;

  function updateWeekday(key, span) {
    setHours({ ...hours, preset: "custom", weekdays: { ...hours.weekdays, [key]: span } });
  }

  function applyPreset(preset) {
    const match = (hours.presets || []).find((item) => item.id === preset);
    if (!match || !match.weekdays) {
      setHours({ ...hours, preset: "custom" });
      return;
    }
    setHours({ ...hours, preset, weekdays: match.weekdays });
  }

  return (
    <div>
      <div className="row">
        <label>Weekly hours
          <select value={hours.preset} onChange={(event) => applyPreset(event.target.value)}>
            {(hours.presets || []).map((preset) => (
              <option key={preset.id} value={preset.id}>{preset.label}</option>
            ))}
          </select>
        </label>
        <label>Planning window (days)
          <input
            type="number"
            min="1"
            max="14"
            value={hours.horizon_days}
            onChange={(event) => setHours({ ...hours, horizon_days: Number(event.target.value) })}
          />
        </label>
      </div>
      <div className="hours-grid">
        {WEEKDAYS.map(([key, label]) => {
          const span = hours.weekdays?.[key];
          return (
            <div className="hours-row" key={key}>
              <span>{label}</span>
              <label><input type="checkbox" checked={Boolean(span)} onChange={(event) => updateWeekday(key, event.target.checked ? ["09:00", "17:00"] : null)} /> Open</label>
              <input type="time" disabled={!span} value={span?.[0] || "09:00"} onChange={(event) => updateWeekday(key, [event.target.value, span?.[1] || "17:00"])} />
              <input type="time" disabled={!span} value={span?.[1] || "17:00"} onChange={(event) => updateWeekday(key, [span?.[0] || "09:00", event.target.value])} />
            </div>
          );
        })}
      </div>
      <ExceptionEditor hours={hours} setHours={setHours} />
      <CalendarPicker calendars={calendars} onToggle={onToggleCalendar} run={run} />
    </div>
  );
}

function ExceptionEditor({ hours, setHours }) {
  const [day, setDay] = useState("");
  const [closed, setClosed] = useState(false);
  const [start, setStart] = useState("09:00");
  const [end, setEnd] = useState("17:00");
  const exceptions = hours.exceptions || {};

  function addException() {
    if (!day) return;
    setHours({
      ...hours,
      exceptions: { ...exceptions, [day]: closed ? null : [start, end] },
    });
  }

  return (
    <div>
      <h3>One-off date</h3>
      <div className="row">
        <label>Date<input type="date" value={day} onChange={(event) => setDay(event.target.value)} /></label>
        <label><input type="checkbox" checked={closed} onChange={(event) => setClosed(event.target.checked)} /> Closed</label>
        <label>Start<input type="time" value={start} disabled={closed} onChange={(event) => setStart(event.target.value)} /></label>
        <label>End<input type="time" value={end} disabled={closed} onChange={(event) => setEnd(event.target.value)} /></label>
        <button type="button" className="secondary" onClick={addException}>Save date</button>
      </div>
      {Object.keys(exceptions).length > 0 && (
        <ul>
          {Object.entries(exceptions).map(([date, span]) => (
            <li key={date}>
              {date}: {span ? `${span[0]}–${span[1]}` : "closed"}
              <button type="button" className="secondary" onClick={() => {
                const next = { ...exceptions };
                delete next[date];
                setHours({ ...hours, exceptions: next });
              }}>Remove</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function CalendarPicker({ calendars, onToggle, run }) {
  const [auth, setAuth] = useState(null);
  useEffect(() => {
    api.googleAuth().then(setAuth).catch(() => setAuth(null));
  }, []);
  if (!calendars) return null;
  return (
    <div>
      <h3>Calendars</h3>
      {auth?.secret_loaded ? (
        <p><a href="/api/auth/google">Connect Google Calendar</a></p>
      ) : (
        <p className="muted">Add GOOGLE_CLIENT_SECRET in the project .env file, then restart the backend before connecting.</p>
      )}
      <p className="muted">
        {calendars.mode === "google"
          ? "Checked calendars contribute busy time. Study blocks are written only to the destination calendar, and personal events are never moved or deleted."
          : "Google is not connected, so availability comes from the local calendar, including events already saved there."}
      </p>
      {calendars.calendars.map((calendar) => (
        <label key={calendar.id} className="check-line">
          <input
            type="checkbox"
            checked={calendar.selected}
            disabled={calendar.destination}
            onChange={() => run(() => onToggle(calendar))}
          />
          {calendar.summary}{calendar.destination ? " · destination" : ""}
        </label>
      ))}
    </div>
  );
}

export function ModelPanel({ model, reward, penalty, exam, block, planningTime, run }) {
  const [graph, setGraph] = useState(null);
  const [active, setActive] = useState("Outcome");
  const [explanation, setExplanation] = useState(null);

  useEffect(() => {
    api.model(model).then(setGraph).catch(() => setGraph(null));
  }, [model]);

  useEffect(() => {
    if (!exam) {
      setExplanation(null);
      return;
    }
    const days = block?.days_state || daysState(exam.exam_start, planningTime);
    const notes = {};
    if (block?.calendar_limited && block.preferred_action) notes[block.preferred_action] = block.selected_day_note || "";
    api.explain({
      exam_id: exam.id,
      model,
      days_to_exam: days,
      success_reward: Number(reward),
      stress_penalty: Number(penalty),
      calendar_notes: notes,
    }).then(setExplanation).catch(() => setExplanation(null));
  }, [exam, block, model, reward, penalty, planningTime]);

  if (!graph) return <section><h2>Bayesian model</h2><p className="muted">Loading the network used by the planner.</p></section>;
  const node = graph.nodes.find((item) => item.id === active) || graph.nodes[0];

  return (
    <section>
      <h2>Bayesian model · {graph.label}</h2>
      <p>{graph.summary}</p>
      <p className="muted">{graph.utility.formula}. Defaults stay at {graph.utility.success_reward} for a pass and {graph.utility.stress_penalty} for high stress so model changes come from the probabilities.</p>
      <div className="legend">
        {Object.entries(ROLE_LABELS).map(([role, label]) => <span key={role} className={`role role-${role}`}>{label}</span>)}
      </div>
      <div className="graph-wrap">
        <svg viewBox="0 0 1120 390" className="graph" role="img" aria-label="Bayesian network">
          {graph.edges.map((edge) => {
            const from = center(POSITIONS[edge.source]);
            const to = center(POSITIONS[edge.target]);
            return <line key={`${edge.source}-${edge.target}`} x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} />;
          })}
        </svg>
        {graph.nodes.map((item) => (
          <button
            type="button"
            key={item.id}
            className={`node role-${item.role}${item.id === node.id ? " node-active" : ""}`}
            style={{ left: POSITIONS[item.id][0], top: POSITIONS[item.id][1] }}
            onClick={() => setActive(item.id)}
          >
            <strong>{item.id}</strong>
            <small>{ROLE_LABELS[item.role]}</small>
          </button>
        ))}
      </div>
      <NodeDetail node={node} explanation={explanation} />
      <Explanation explanation={explanation} />
    </section>
  );
}

function center(position) {
  return [position[0] + 72, position[1] + 24];
}

function daysState(examStart, planningTime) {
  if (!examStart || !planningTime) return "later";
  const days = Math.round((Date.parse(examStart.slice(0, 10)) - Date.parse(planningTime.slice(0, 10))) / 86400000);
  return days < 3 ? "near" : "later";
}

function NodeDetail({ node, explanation }) {
  const marginal = explanation?.mastery?.[node.id];
  const actionRows = node.id === "Action" ? explanation?.actions : null;
  const outcome = node.id === "Outcome" ? explanation?.actions?.find((item) => item.preferred) : null;
  return (
    <article className="card">
      <h3>{node.id}</h3>
      <p>{node.meaning}</p>
      <p><strong>Values:</strong> {node.states.join(", ")}</p>
      <p><strong>Parents:</strong> {node.parents.length ? node.parents.join(", ") : "none — this is a root"}</p>
      {marginal && (
        <p><strong>Inferred for this scenario:</strong> P(low) {marginal.low}, P(high) {marginal.high}</p>
      )}
      {actionRows && (
        <ul>
          {actionRows.map((item) => (
            <li key={item.action}>{item.label}: P(pass) {item.p_success}, P(high stress) {item.p_high_stress}, EU {item.expected_utility}{item.preferred ? " · preferred" : ""}{item.calendar_blocked ? " · calendar cannot fit it" : ""}</li>
          ))}
        </ul>
      )}
      {outcome && (
        <p><strong>Queried for {outcome.label}:</strong> {outcome.terms.map((term) => `${term.label} ${term.probability}`).join("; ")}</p>
      )}
      <CptTable cpt={node.cpt} />
    </article>
  );
}

function CptTable({ cpt }) {
  if (!cpt) return null;
  if (cpt.kind === "prior") {
    return (
      <table>
        <caption>{cpt.note || "Prior"}</caption>
        <tbody>
          {cpt.rows.map((row) => <tr key={row.state}><td>{row.state}</td><td>{row.probability}</td></tr>)}
        </tbody>
      </table>
    );
  }
  if (cpt.kind === "conditional") {
    return (
      <table>
        <caption>P(mastery | difficulty). The same table is used by every model.</caption>
        <thead><tr><th>Difficulty</th><th>P(low)</th><th>P(high)</th></tr></thead>
        <tbody>
          {cpt.rows.map((row) => <tr key={row.difficulty}><td>{row.difficulty}</td><td>{row.low}</td><td>{row.high}</td></tr>)}
        </tbody>
      </table>
    );
  }
  return (
    <div>
      <p>{cpt.note}</p>
      <p><strong>P(pass | days, current stress, action) for n_low = 0, 1, 2, 3</strong></p>
      <ProbabilityTables table={cpt.success} />
      <p><strong>P(high stress afterward | days, current stress, action)</strong></p>
      <ProbabilityTables table={cpt.post_stress} />
    </div>
  );
}

function ProbabilityTables({ table }) {
  if (!table) return null;
  return Object.entries(table).map(([days, stresses]) => (
    <div key={days}>
      <h4>{days}</h4>
      {Object.entries(stresses).map(([stress, actions]) => (
        <p key={stress}>Current stress {stress}: {Object.entries(actions).map(([action, row]) => `${action} [${row.join(", ")}]`).join(" · ")}</p>
      ))}
    </div>
  ));
}

function Explanation({ explanation }) {
  if (!explanation) return <p className="muted">Select an exam to see the evidence, the inferred mastery, and one worked utility calculation.</p>;
  return (
    <article className="card">
      <h3>Why this recommendation</h3>
      <p>{explanation.plain}</p>
      <h4>Evidence</h4>
      <ul>{explanation.observed.map((line) => <li key={line}>{line}</li>)}</ul>
      {explanation.inferred.length > 0 && (
        <>
          <h4>Inferred</h4>
          <ul>{explanation.inferred.map((line) => <li key={line}>{line}</li>)}</ul>
        </>
      )}
      <h4>Worked expected utility</h4>
      {explanation.actions.map((action) => (
        <div key={action.action}>
          <p>
            <strong>{action.label}</strong>
            {action.preferred ? " · highest expected utility" : ""}
            {action.calendar_blocked ? " · preferred by the model, but the calendar cannot fit it" : ""}
          </p>
          <ul>
            {action.terms.map((term) => (
              <li key={term.state}>{term.label}: {term.probability} × {term.utility} = {term.product}</li>
            ))}
          </ul>
          <p className="muted">{action.shortcut}</p>
        </div>
      ))}
    </article>
  );
}

export function ComparePanel({ models, onCompare, canCompare, run }) {
  return (
    <section>
      <h2>Compare models</h2>
      <p className="muted">Each column uses the same exams, evidence, weekly hours, and calendar. Comparison only refreshes this preview. It does not write to Google Calendar.</p>
      <button type="button" disabled={!canCompare} onClick={() => run(onCompare)}>Compare the three models</button>
      {models.map((model) => (
        <article className="card" key={model.model}>
          <h3>{model.label}</h3>
          {model.blocks.map((block) => (
            <div key={block.id}>
              <p>
                <strong>{block.course}</strong> · P(pass) {block.p_success} · P(high stress) {block.p_high_stress}
              </p>
              <p>
                EU intensive {block.utilities.intensive}, light {block.utilities.light}, rest {block.utilities.rest}.
                Recommended {block.action_label} on {block.local_date} · {block.slot_label}.
              </p>
              {block.calendar_limited && <p className="deferral">{block.selected_day_note}</p>}
              {block.deferral && <p className="deferral">{block.deferral}</p>}
            </div>
          ))}
        </article>
      ))}
    </section>
  );
}
