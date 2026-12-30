"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { isCsvName, MAX_ROWS } from "@/lib/check-csv";
import { formatNumber } from "@/lib/format";
import type { SalesFile } from "@/lib/report";
import { uploadSalesFile } from "@/lib/upload";
import { PageHeader } from "./page-parts";
import { useReportState } from "./report-provider";
import { useShowDetails } from "./use-show-details";

const messageOf = (error: unknown) => (error instanceof Error ? error.message : "Please try again.");

export function FilesPage() {
  const { reload } = useReportState();
  const { detailsRef, showDetails } = useShowDetails();
  const router = useRouter();
  const wanted = useSearchParams().get("show");
  const [files, setFiles] = useState<SalesFile[] | null>(null);
  const [selectedId, setSelectedId] = useState(wanted);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const selected = files?.find((file) => file.id === selectedId) ?? files?.find((file) => file.current) ?? files?.[0];

  const loadFiles = useCallback(async () => {
    try {
      setFiles(await api<SalesFile[]>("files"));
      setError("");
    } catch (problem) {
      setError(messageOf(problem));
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the state is set after the request, not during the effect.
    void loadFiles();
  }, [loadFiles]);

  /** Runs one change, then shows the new list and results. */
  async function change(label: string, action: () => Promise<SalesFile>) {
    setBusy(label);
    setError("");
    try {
      const file = await action();
      setSelectedId(file.id);
      await Promise.all([loadFiles(), reload()]);
      return file;
    } catch (problem) {
      setError(messageOf(problem));
    } finally {
      setBusy("");
    }
  }

  function pick(input: HTMLInputElement) {
    const file = input.files?.[0];
    // Cleared so that choosing the same corrected file again is noticed.
    input.value = "";
    if (!file) return;
    if (!isCsvName(file.name)) {
      setError("That is not a CSV file. Save it as CSV and choose it again.");
      return;
    }
    void change(`Checking ${file.name}…`, () => uploadSalesFile(file));
  }

  async function showResults(file: SalesFile) {
    const used = file.current || (await change("Opening the results…", () => api(`files/${file.id}/use`, { method: "POST" })));
    if (used) router.push("/dashboard");
  }

  return (
    <>
      <PageHeader title="Your sales files" text="Add a newer file each month to keep your results up to date" />
      <label className="flex cursor-pointer flex-col items-center gap-2 rounded-[14px] border-2 border-dashed border-brand bg-tint px-[18px] py-[26px] text-center">
        <b className="text-[19px]">Choose a sales file (CSV)</b>
        <span className="text-[15px] text-muted">6 to 36 months of orders, up to {formatNumber(MAX_ROWS)} rows</span>
        <input
          type="file"
          accept=".csv,text/csv"
          disabled={!!busy}
          onChange={(event) => pick(event.target)}
          className="min-h-11 max-w-full pt-2 text-[15px] file:mr-2.5 file:cursor-pointer file:rounded-lg file:border-0 file:bg-brand file:px-3.5 file:py-2 file:font-medium file:text-white"
        />
        <span role="status" className={error ? "font-medium text-bad" : "text-muted"}>
          {busy || error}
        </span>
      </label>
      <p className="text-[15px]">
        Not sure what the file needs?{" "}
        <Link href="/guide" className="font-medium text-brand">
          Get the file format and guide
        </Link>
      </p>
      {!files && !error && <p className="text-muted">Loading your files…</p>}
      {files && selected && (
        <div className="grid items-start gap-x-10 gap-y-6 lg:grid-cols-[1fr_2fr]">
          <div className="flex min-w-0 flex-col gap-2">
            {files.map((file) => (
              <button
                key={file.id}
                type="button"
                onClick={() => {
                  setSelectedId(file.id);
                  showDetails();
                }}
                aria-pressed={file === selected}
                className={`flex flex-col gap-0.5 rounded-[10px] px-4 py-3.5 text-left transition-colors ${
                  file === selected ? "bg-brand text-white" : "bg-tint hover:bg-line"
                }`}
              >
                <span className="font-medium wrap-anywhere">{file.name}</span>
                <span className="text-[15px]">
                  {file.check.label}
                  {file.current && ", used for your results"}
                </span>
              </button>
            ))}
          </div>
          <div ref={detailsRef} className="min-w-0 scroll-mt-4">
            <FileDetails
              file={selected}
              busy={!!busy}
              onShowResults={() => void showResults(selected)}
              onSkipRows={() =>
                void change("Calculating again…", () => api(`files/${selected.id}/skip-rows`, { method: "POST" }))
              }
            />
          </div>
        </div>
      )}
    </>
  );
}

type FileDetailsProps = { file: SalesFile; busy: boolean; onShowResults: () => void; onSkipRows: () => void };

function FileDetails({ file, busy, onShowResults, onSkipRows }: FileDetailsProps) {
  const { heading, text, fixes, notes, skippable, status } = file.check;
  return (
    <article aria-live="polite" className="flex min-w-0 flex-col gap-4 rounded-2xl border border-line-strong p-[clamp(18px,2.4vw,28px)]">
      <h2 className="text-2xl">{heading}</h2>
      <p>{text}</p>
      {[...fixes, ...notes].length > 0 && (
        <ul className="list-disc pl-5">
          {[...fixes, ...notes].map((line) => (
            <li key={line} className="py-0.5 wrap-anywhere">
              {line}
            </li>
          ))}
        </ul>
      )}
      {skippable && (
        <div className="flex flex-col items-start gap-2.5">
          <p>
            {formatNumber(skippable.count)} of {formatNumber(skippable.total)} rows cannot be read. You can fix them, or see
            your results without them.
          </p>
          <Button disabled={busy} onClick={onSkipRows}>
            Leave {skippable.count === 1 ? "this row" : "these rows"} out
          </Button>
        </div>
      )}
      {status !== "blocked" && (
        <div>
          <Button disabled={busy} onClick={onShowResults}>
            See the results
          </Button>
        </div>
      )}
    </article>
  );
}
