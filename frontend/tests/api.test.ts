import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { api, ApiError, fetchReportPdf, newWorkspaceId, OfflineError, sendJson } from "../src/lib/api.ts";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

let saved: Map<string, string>;
let sent: { url: string; init: RequestInit }[];

/** Makes the next calls to fetch give this answer, and records what was sent. */
function answerWith(answer: () => Response) {
  globalThis.fetch = async (url, init) => {
    sent.push({ url: String(url), init: init ?? {} });
    return answer();
  };
}

beforeEach(() => {
  saved = new Map();
  sent = [];
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => saved.get(key) ?? null,
      setItem: (key: string, value: string) => void saved.set(key, value),
    },
  });
});

test("a workspace id is a random UUID", () => {
  assert.match(newWorkspaceId(), UUID);
  assert.notEqual(newWorkspaceId(), newWorkspaceId());
});

test("the same workspace id is sent with every request", async () => {
  answerWith(() => Response.json({ ok: true }));
  await api("report");
  await sendJson("ask", { question: "Why?" });
  const ids = sent.map(({ init }) => new Headers(init.headers).get("X-Workspace-Id"));
  assert.match(ids[0] ?? "", UUID);
  assert.equal(ids[0], ids[1]);
  assert.equal(sent[1].url, "/api/ask");
  assert.equal(sent[1].init.method, "POST");
  assert.equal(sent[1].init.body, '{"question":"Why?"}');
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
