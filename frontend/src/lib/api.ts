/** Talks to the Python API. next.config.ts passes /api on to it. */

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

function errorMessage(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  return typeof detail === "string" ? detail : "Something went wrong. Please try again.";
}

/** Sends a request. An answer of any other type than expected means the API is not there. */
async function request(path: string, init: RequestInit, type: string): Promise<Response> {
  let response: Response;
  try {
    // The sign-in cookie goes along by itself: /api is on the website's own address.
    response = await fetch(`/api/${path}`, init);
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
