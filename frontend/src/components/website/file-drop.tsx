"use client";

import { useRouter } from "next/navigation";
import { useState, type DragEvent } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import { ApiError } from "@/lib/api";
import { checkCsv, EXPECTED_COLUMNS, isCsvName, MAX_ROWS, type CsvCheck } from "@/lib/check-csv";
import { formatNumber } from "@/lib/format";
import { keepFile } from "@/lib/pending-file";
import { uploadSalesFile } from "@/lib/upload";

/** `file` is missing for the sample, which has nothing to send. */
type Result = (CsvCheck & { fileName: string; file?: File }) | { error: string } | null;
type Checked = CsvCheck & { fileName: string; file?: File };

const SAMPLE_RESULT: Result = { fileName: "noor_threads_sales.csv", rowCount: 2937, missingColumns: [] };

const STEPS = ["Choose file", "Quick check", "Your results"];

/** The upload card: it changes in place, so the next button is always in view. */
export function FileDrop() {
  const [result, setResult] = useState<Result>(null);
  const [dragging, setDragging] = useState(false);
  const [sending, setSending] = useState(false);
  const checked = result && !("error" in result) ? result : null;
  const step = sending ? 3 : checked ? 2 : 1;

  async function read(file: File | undefined) {
    if (!file || sending) return;
    if (!isCsvName(file.name)) {
      setResult({ error: "That is not a CSV file. Save it as CSV and try again." });
      return;
    }
    try {
      setResult({ fileName: file.name, file, ...checkCsv(await file.text()) });
    } catch {
      setResult({ error: "We could not read this file. Try saving it again as CSV." });
    }
  }

  function handleDrag(event: DragEvent) {
    event.preventDefault();
    setDragging(true);
  }

  function handleDragLeave(event: DragEvent) {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    void read(event.dataTransfer.files[0]);
  }

  return (
    <div
      id="upload"
      onDragOver={handleDrag}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className={`flex flex-col gap-3 rounded-[16px] border bg-white p-4 transition-shadow ${dragging ? "border-brand ring-4 ring-brand-light" : "border-brand-light"}`}
    >
      <ol className="flex gap-2 text-[14px]">
        {STEPS.map((label, index) => (
          <li
            key={label}
            aria-current={index + 1 === step ? "step" : undefined}
            className={`flex-1 border-t-[3px] pt-1.5 transition-colors duration-500 ${index < step ? "border-brand text-ink" : "border-line text-muted"}`}
          >
            {index + 1}. {label}
          </li>
        ))}
      </ol>

      {checked ? (
        <CheckResult result={checked} sending={sending} onSending={setSending} onReset={() => setResult(null)} />
      ) : (
        <>
          <label className="flex cursor-pointer flex-col items-center gap-2 rounded-[12px] border-2 border-dashed border-brand px-4 py-4 text-center transition-colors hover:bg-tint">
            <UploadIcon />
            <b>{dragging ? "Let go to check your file" : "Drag your CSV here"}</b>
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={(event) => void read(event.target.files?.[0])}
              className="peer sr-only"
            />
            <span className={buttonClass("primary", "peer-focus-visible:outline-3 peer-focus-visible:outline-offset-3 peer-focus-visible:outline-ink")}>
              Choose file
            </span>
            <span className="text-[14px] text-muted">Checked in your browser first. Sent only when you press See my results.</span>
          </label>
          <button type="button" onClick={() => setResult(SAMPLE_RESULT)} className="self-start text-base font-medium text-brand">
            No file? Try the sample →
          </button>
          <a href="/guide" className="self-start text-base font-medium text-brand">
            Get the file format →
          </a>
        </>
      )}

      <p aria-live="polite" className={result && "error" in result ? "font-medium text-bad" : "sr-only"}>
        {result && ("error" in result ? result.error : statusText(result))}
      </p>
    </div>
  );
}

function isReady({ rowCount, missingColumns }: CsvCheck): boolean {
  return rowCount > 0 && rowCount <= MAX_ROWS && missingColumns.length === 0;
}

function statusText(result: Checked): string {
  return isReady(result) ? "Your file looks ready" : "Almost there";
}

type CheckResultProps = {
  result: Checked;
  sending: boolean;
  onSending: (sending: boolean) => void;
  onReset: () => void;
};

function CheckResult({ result, sending, onSending, onReset }: CheckResultProps) {
  const { fileName, file, rowCount, missingColumns } = result;
  const rowsOk = rowCount > 0 && rowCount <= MAX_ROWS;

  return (
    <>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <b className="text-lg">{statusText(result)}</b>
        <button type="button" onClick={onReset} disabled={sending} className="text-[15px] font-medium text-brand">
          Change file
        </button>
      </div>
      <p className="text-[15px] text-muted wrap-anywhere">
        {fileName}
        {" · "}
        <span className={rowsOk ? "text-good" : "text-bad"}>
          {formatNumber(rowCount)} {rowCount === 1 ? "row" : "rows"}{rowCount > MAX_ROWS && `, limit is ${formatNumber(MAX_ROWS)}`}
        </span>
      </p>
      <ul aria-label="Columns" className="flex flex-wrap gap-1.5 text-[14px]">
        {EXPECTED_COLUMNS.map((column, index) => {
          const found = !missingColumns.includes(column);
          return (
            <li
              key={column}
              style={{ animationDelay: `${index * 90}ms` }}
              className={`animate-pop rounded-lg border px-2 py-0.5 ${found ? "border-good text-good" : "border-bad font-medium text-bad"}`}
            >
              {found ? "✓" : "✕"} {column}
              {!found && " not found"}
            </li>
          );
        })}
      </ul>
      {file && rowCount > 0 ? (
        <SendFile key={file.name + file.lastModified} file={file} sending={sending} onSending={onSending} />
      ) : file ? (
        <p className="text-[15px] text-muted">There are no orders in this file. Export it again.</p>
      ) : (
        <>
          <a href="#live" className={buttonClass()}>
            See sample results
          </a>
          <p className="text-[15px] text-muted">This is a sample. Choose your own file to see your results.</p>
        </>
      )}
    </>
  );
}

type SendFileProps = { file: File; sending: boolean; onSending: (sending: boolean) => void };

/** Sends the file and opens the dashboard, or the page that says what to fix. */
function SendFile({ file, sending, onSending }: SendFileProps) {
  const router = useRouter();
  const [error, setError] = useState("");

  async function send() {
    onSending(true);
    setError("");
    try {
      const { id, check } = await uploadSalesFile(file);
      router.push(check.status === "blocked" ? `/dashboard/files?show=${id}` : "/dashboard");
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 401) {
        // The file waits here and is sent as soon as the account is ready.
        keepFile(file);
        router.push("/signup");
        return;
      }
      setError(problem instanceof Error ? problem.message : "Please try again.");
      onSending(false);
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <Button onClick={() => void send()} disabled={sending}>
        {sending ? "Working out your results…" : "See my results →"}
      </Button>
      {error && <p className="font-medium text-bad">{error}</p>}
      <p className="text-[14px] text-muted">The full check runs next. If something needs fixing, we tell you what and where.</p>
    </div>
  );
}

function UploadIcon() {
  return (
    <svg width="30" height="30" viewBox="0 0 44 44" fill="none" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="stroke-brand">
      <path d="M22 29V8M14 16l8-8 8 8M7 28v8h30v-8" />
    </svg>
  );
}
