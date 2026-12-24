/** Talks to the Python API. next.config.ts passes /api on to it. */

const WORKSPACE_KEY = "businesspulse-workspace";

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

/** The Python API is not running, or cannot be reached. */
export class OfflineError extends Error {
  constructor() {
    super("The results service is not running. Start it and try again.");
  }
}

/** A random id. crypto.randomUUID is missing on plain http pages, such as a phone on the same Wi-Fi. */
export function newWorkspaceId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

/** Until login exists, each browser has its own files and results. */
function workspaceId(): string {
  const saved = localStorage.getItem(WORKSPACE_KEY);
  if (saved) return saved;
  const created = newWorkspaceId();
  localStorage.setItem(WORKSPACE_KEY, created);
  return created;
}

function errorMessage(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  return typeof detail === "string" ? detail : "Something went wrong. Please try again.";
}

/** Sends a request. An answer of any other type than expected means the API is not there. */
async function request(path: string, init: RequestInit, type: string): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      ...init,
      headers: { ...init.headers, "X-Workspace-Id": workspaceId() },
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new OfflineError();
  }
  // When the API is down, Next.js itself answers with a plain 500 page.
  const expected = response.ok ? type : "application/json";
  if (!response.headers.get("content-type")?.includes(expected)) throw new OfflineError();
  if (!response.ok) throw new ApiError(errorMessage(await response.json()), response.status);
  return response;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await request(path, init, "application/json");
  return (await response.json()) as T;
}

/** The report of the current sales file as a PDF. */
export async function fetchReportPdf(): Promise<Blob> {
  const response = await request("report/pdf", {}, "application/pdf");
  return response.blob();
}

export function sendJson<T>(path: string, body: unknown, init: RequestInit = {}): Promise<T> {
  return api<T>(path, {
    method: "POST",
    ...init,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
