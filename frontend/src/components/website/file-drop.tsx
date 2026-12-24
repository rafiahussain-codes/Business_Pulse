"use client";

import { useRouter } from "next/navigation";
import { useState, type DragEvent } from "react";
import { Button } from "@/components/ui/button";
import { checkCsv, EXPECTED_COLUMNS, isCsvName, MAX_ROWS, type CsvCheck } from "@/lib/check-csv";
import { formatNumber } from "@/lib/format";
import { uploadSalesFile } from "@/lib/upload";

/** `file` is missing for the sample, which has nothing to send. */
type Result = (CsvCheck & { fileName: string; file?: File }) | { error: string } | null;

const SAMPLE_RESULT: Result = { fileName: "noor_threads_sales.csv", rowCount: 2937, missingColumns: [] };

export function FileDrop() {
  const [result, setResult] = useState<Result>(null);

  async function read(file: File | undefined) {
    if (!file) return;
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

  function handleDrop(event: DragEvent) {
    event.preventDefault();
    void read(event.dataTransfer.files[0]);
  }

  return (
    <>
      <label
        onDragOver={(event) => event.preventDefault()}
        onDrop={handleDrop}
        className="flex cursor-pointer flex-col items-center gap-1.5 rounded-[14px] border-2 border-dashed border-brand bg-white px-[18px] py-[22px] text-center"
      >
        <UploadIcon />
        <b className="text-[19px]">Drop your CSV, or choose a file</b>
        <span className="text-[15px] text-muted">First we check it here in your browser. It is sent only when you press See my results.</span>
        <input
          type="file"
          accept=".csv,text/csv"
          onChange={(event) => void read(event.target.files?.[0])}
          className="min-h-11 max-w-full pt-2.5 text-[15px] file:mr-2.5 file:cursor-pointer file:rounded-lg file:border-0 file:bg-brand file:px-3.5 file:py-2 file:font-medium file:text-white"
        />
      </label>
      <div>
        <Button variant="outline" onClick={() => setResult(SAMPLE_RESULT)}>
          No file? Try the sample
        </Button>
      </div>
      <div aria-live="polite" className="flex flex-col gap-2">
        <CheckResult result={result} />
      </div>
    </>
  );
}

function CheckResult({ result }: { result: Result }) {
  if (!result) {
    return (
      <>
        <b className="text-lg">Waiting for your file</b>
        <p className="text-[15px] text-muted">
          We look for the date, product, quantity, price, cost, discount and order status.
        </p>
      </>
    );
  }
  if ("error" in result) return <b className="text-lg">{result.error}</b>;

  const { fileName, file, rowCount, missingColumns } = result;
  const rowsOk = rowCount > 0 && rowCount <= MAX_ROWS;
  const columnsOk = missingColumns.length === 0;
  const found = EXPECTED_COLUMNS.length - missingColumns.length;

  return (
    <>
      <b className="text-lg">{rowsOk && columnsOk ? "Your file looks ready" : "Almost there"}</b>
      <dl>
        <ResultLine label="File" value={fileName} />
        <ResultLine
          label="Rows found"
          value={formatNumber(rowCount) + (rowCount > MAX_ROWS ? `, limit is ${formatNumber(MAX_ROWS)}` : "")}
          ok={rowsOk}
        />
        <ResultLine label="Columns found" value={`${found} of ${EXPECTED_COLUMNS.length}`} ok={columnsOk} />
        {!columnsOk && <ResultLine label="Not found" value={missingColumns.join(", ")} ok={false} />}
      </dl>
      {file && rowCount > 0 ? (
        <SendFile key={file.name + file.lastModified} file={file} />
      ) : (
        <p className="text-[15px] text-muted">
          {file ? "There are no orders in this file. Export it again." : "This is a sample. Choose your own file to see your results."}
        </p>
      )}
    </>
  );
}

/** Sends the file and opens the dashboard, or the page that says what to fix. */
function SendFile({ file }: { file: File }) {
  const router = useRouter();
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  async function send() {
    setSending(true);
    setError("");
    try {
      const { id, check } = await uploadSalesFile(file);
      router.push(check.status === "blocked" ? `/dashboard/files?show=${id}` : "/dashboard");
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Please try again.");
      setSending(false);
    }
  }

  return (
    <div className="flex flex-col items-start gap-2">
      <Button onClick={() => void send()} disabled={sending}>
        {sending ? "Working out your results…" : "See my results"}
      </Button>
      {error && <p className="font-medium text-bad">{error}</p>}
      <p className="text-[15px] text-muted">
        The full check runs next. If something needs fixing, we tell you what and where.
      </p>
    </div>
  );
}

function ResultLine({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  const color = ok === undefined ? "text-ink" : ok ? "text-good" : "text-bad";
  return (
    <div className="flex justify-between gap-3.5 border-t border-line py-2">
      <dt>{label}</dt>
      <dd className={`min-w-0 text-right font-bold wrap-anywhere ${color}`}>{value}</dd>
    </div>
  );
}

function UploadIcon() {
  return (
    <svg width="36" height="36" viewBox="0 0 44 44" fill="none" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="stroke-brand">
      <path d="M22 29V8M14 16l8-8 8 8M7 28v8h30v-8" />
    </svg>
  );
}
