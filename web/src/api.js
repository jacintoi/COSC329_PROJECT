async function request(path, options = {}) {
  const headers = options.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  const response = await fetch(path, { ...options, headers });
  const text = await response.text();
  const payload = text ? JSON.parse(text) : {};
  if (!response.ok) {
    throw new Error(payload.detail || "The request failed.");
  }
  return payload;
}

export const api = {
  previewImport: (body) => request("/api/imports/preview", { method: "POST", body: JSON.stringify(body) }),
  saveImport: (body) => request("/api/imports/save", { method: "POST", body: JSON.stringify(body) }),
  exams: (now, timezone) => request(`/api/exams?now=${encodeURIComponent(now)}&timezone=${encodeURIComponent(timezone)}`),
  updateExam: (id, body) => request(`/api/exams/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteExam: (id) => request(`/api/exams/${id}`, { method: "DELETE" }),
  addMaterial: (id, body) => request(`/api/exams/${id}/materials`, { method: "POST", body: JSON.stringify(body) }),
  uploadFiles: (id, form) => request(`/api/exams/${id}/materials/file`, { method: "POST", body: form }),
  suggest: (id, materialId) => request(`/api/exams/${id}/materials/${materialId}/suggest`, { method: "POST" }),
  saveTasks: (id, tasks) => request(`/api/exams/${id}/tasks`, { method: "PUT", body: JSON.stringify({ tasks }) }),
  addTask: (id, task) => request(`/api/exams/${id}/tasks`, { method: "POST", body: JSON.stringify(task) }),
  canvasCandidates: (now, timezone) =>
    request(`/api/canvas/candidates?now=${encodeURIComponent(now)}&timezone=${encodeURIComponent(timezone)}`),
  canvasFiles: () => request("/api/canvas/files"),
  previewPlan: (body) => request("/api/plan/preview", { method: "POST", body: JSON.stringify(body) }),
  comparePlan: (body) => request("/api/plan/compare", { method: "POST", body: JSON.stringify(body) }),
  commitPlan: (body) => request("/api/plan/commit", { method: "POST", body: JSON.stringify(body) }),
  model: (name) => request(`/api/model?name=${encodeURIComponent(name)}`),
  explain: (body) => request("/api/model/explain", { method: "POST", body: JSON.stringify(body) }),
  hours: () => request("/api/hours"),
  saveHours: (body) => request("/api/hours", { method: "PUT", body: JSON.stringify(body) }),
  googleAuth: () => request("/api/auth/google/status"),
  calendars: () => request("/api/calendars"),
  saveCalendars: (ids) => request("/api/calendars", { method: "PUT", body: JSON.stringify({ ids }) }),
  demoScenario: () => request("/api/demo/scenario", { method: "POST", body: JSON.stringify({}) }),
  occupySlot: (body) => request("/api/demo/occupy", { method: "POST", body: JSON.stringify(body) }),
};
