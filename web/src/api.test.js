import assert from "node:assert/strict";
import { afterEach, describe, it, mock } from "node:test";
import { api } from "./api.js";

afterEach(() => {
  mock.restoreAll();
});

describe("dashboard API client", () => {
  it("returns parsed JSON when the request succeeds", async () => {
    const fetchMock = mock.fn(async () => ({
      ok: true,
      text: async () => JSON.stringify({ ok: true }),
    }));
    mock.method(globalThis, "fetch", fetchMock);

    const payload = await api.hours();
    assert.deepEqual(payload, { ok: true });
    assert.equal(fetchMock.mock.calls[0].arguments[0], "/api/hours");
  });

  it("raises the API detail when the request fails", async () => {
    mock.method(globalThis, "fetch", async () => ({
      ok: false,
      text: async () => JSON.stringify({ detail: "Select at least one exam." }),
    }));

    await assert.rejects(() => api.previewPlan({ exam_ids: [] }), { message: "Select at least one exam." });
  });

  it("does not set a JSON content type for file uploads", async () => {
    const fetchMock = mock.fn(async () => ({
      ok: true,
      text: async () => JSON.stringify({ id: "exam-1" }),
    }));
    mock.method(globalThis, "fetch", fetchMock);
    const form = new FormData();
    form.set("concepts", "Practice set");

    await api.uploadFiles("exam-1", form);

    const options = fetchMock.mock.calls[0].arguments[1];
    assert.equal(fetchMock.mock.calls[0].arguments[0], "/api/exams/exam-1/materials/file");
    assert.equal(options.method, "POST");
    assert.equal(options.body, form);
    assert.deepEqual(options.headers, {});
  });
});
