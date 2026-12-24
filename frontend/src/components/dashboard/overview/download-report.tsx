"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { fetchReportPdf } from "@/lib/api";

function saveFile(content: Blob, name: string) {
  const url = URL.createObjectURL(content);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  // Some browsers start the download a moment after the click.
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Saves the results of the current sales file as a PDF. */
export function DownloadReport({ fileName }: { fileName: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function download() {
    setBusy(true);
    setError("");
    try {
      saveFile(await fetchReportPdf(), `${fileName.replace(/\.csv$/i, "")} report.pdf`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-start gap-1.5">
      <Button variant="outline" onClick={() => void download()} disabled={busy}>
        {busy ? "Preparing…" : "Download report"}
      </Button>
      {error && (
        <p role="alert" className="max-w-[260px] text-[15px] text-bad">
          {error}
        </p>
      )}
    </div>
  );
}
