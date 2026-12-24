"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import type { Report } from "@/lib/report";
import { useReportState } from "./report-provider";

type PageHeaderProps = { title: string; text?: string; action?: ReactNode };

export function PageHeader({ title, text, action }: PageHeaderProps) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4">
      <div className="flex min-w-0 flex-[1_1_420px] flex-col gap-2.5">
        <h1 className="max-w-[820px] text-[clamp(28px,3vw,40px)] leading-[1.12] tracking-[-0.03em]">{title}</h1>
        {text && <p className="text-muted">{text}</p>}
      </div>
      {action}
    </header>
  );
}

/** Shows the page once results exist, and otherwise says what is missing. */
export function WithReport({ children }: { children: (report: Report) => ReactNode }) {
  const { state, reload } = useReportState();

  switch (state.status) {
    case "ready":
      return children(state.report);
    case "loading":
      return (
        <p role="status" className="text-muted">
          Loading your results…
        </p>
      );
    case "empty":
      return (
        <Notice title="Add your sales file to see your results" text="Choose a CSV file with your orders. It takes a few seconds.">
          <Link href="/dashboard/files" className={buttonClass("primary", "hover:text-white")}>
            Add a sales file
          </Link>
        </Notice>
      );
    case "offline":
      return (
        <Notice title="Your results cannot be loaded" text="The results service is not running. Start it, then try again.">
          <Button onClick={() => void reload()}>Try again</Button>
        </Notice>
      );
    case "error":
      return (
        <Notice title="Something went wrong" text={state.message}>
          <Button onClick={() => void reload()}>Try again</Button>
        </Notice>
      );
  }
}

function Notice({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <div role="status" className="flex flex-col items-start gap-5">
      <PageHeader title={title} text={text} />
      {children}
    </div>
  );
}
