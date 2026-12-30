import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { api, ApiError, fetchReportPdf, OfflineError, sendJson } from "../src/lib/api.ts";

let sent: { url: string; init: RequestInit }[];

/** Makes the next calls to fetch give this answer, and records what was sent. */
function answerWith(answer: () => Response) {
  globalThis.fetch = async (url, init) => {
    sent.push({ url: String(url), init: init ?? {} });
    return answer();
  };
}

beforeEach(() => {
  sent = [];
});

test("JSON is sent as JSON, and no user id is chosen by the browser", async () => {
  answerWith(() => Response.json({ ok: true }));
  await sendJson("ask", { question: "Why?" });
  assert.equal(sent[0].url, "/api/ask");
  assert.equal(sent[0].init.method, "POST");
  assert.equal(sent[0].init.body, '{"question":"Why?"}');
  assert.equal(new Headers(sent[0].init.headers).get("X-Workspace-Id"), null);
});

test("the message from the API is shown to the owner", async () => {
  answerWith(() => Response.json({ detail: "This file is empty." }, { status: 400 }));
  await assert.rejects(api("files"), (error) =>
    error instanceof ApiError && error.status === 400 && error.message === "This file is empty.");
});

test("a list of technical errors is replaced by a plain message", async () => {
  answerWith(() => Response.json({ detail: [{ loc: ["body"] }] }, { status: 422 }));
  await assert.rejects(api("files"), { message: "Something went wrong. Please try again." });
});

test("says the service is not running when it cannot be reached", async () => {
  answerWith(() => { throw new TypeError("fetch failed"); });
  await assert.rejects(api("report"), OfflineError);
  answerWith(() => new Response("Internal Server Error", { status: 500 }));
  await assert.rejects(api("report"), OfflineError);
});

test("the PDF report is fetched, and its errors are readable", async () => {
  answerWith(() => new Response("%PDF-1.4", { headers: { "content-type": "application/pdf" } }));
  assert.equal(await (await fetchReportPdf()).text(), "%PDF-1.4");
  assert.equal(sent[0].url, "/api/report/pdf");
  answerWith(() => Response.json({ detail: "Add a sales file first." }, { status: 404 }));
  await assert.rejects(fetchReportPdf(), { message: "Add a sales file first." });
});
