"use client";

import Link from "next/link";
import { buttonClass } from "@/components/ui/button";
import type { Report } from "@/lib/report";
import { PageHeader, WithReport } from "../page-parts";
import { DownloadReport } from "./download-report";
import { EarningsTable } from "./earnings-table";
import { KeyFigures } from "./key-figures";
import { MarginReasons } from "./margin-reasons";
import { MonthsChart } from "./months-chart";

export function OverviewPage() {
  return <WithReport>{(report) => <OverviewContent key={report.file.id} report={report} />}</WithReport>;
}

function OverviewContent({ report }: { report: Report }) {
  const { overview, currency, hasCost } = report;
  const { nextStep, months, reasons } = overview;

  return (
    <>
      <PageHeader
        title={overview.headline}
        text={overview.period}
        action={<DownloadReport fileName={report.file.name} />}
      />
      <div className="flex flex-col gap-3">
        <KeyFigures figures={overview.figures} />
        <p className="text-muted">{overview.totals}</p>
      </div>
      <section className="flex flex-wrap items-center justify-between gap-x-8 gap-y-[18px] rounded-2xl bg-brand p-[clamp(20px,2.6vw,32px)] text-white">
        <div className="flex min-w-0 flex-[1_1_300px] flex-col gap-1.5">
          <h2 className="text-2xl">{nextStep.title}</h2>
          <p>{nextStep.text}</p>
        </div>
        {nextStep.problemId && (
          <Link href={`/dashboard/problems?show=${nextStep.problemId}`} className={buttonClass("white")}>
            See why and what to do
          </Link>
        )}
      </section>
      <div className={`grid gap-x-[52px] gap-y-[34px] ${reasons ? "xl:grid-cols-[3fr_2fr]" : ""}`}>
        <MonthsChart months={months.items} notes={months.notes} currency={currency} />
        {reasons && <MarginReasons reasons={reasons} />}
      </div>
      <EarningsTable
        tables={overview.tables}
        notes={overview.productNotes}
        footnote={overview.tableNote}
        hasCost={hasCost}
      />
    </>
  );
}
