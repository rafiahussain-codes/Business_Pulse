"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { buttonClass } from "@/components/ui/button";
import type { Problem, Report } from "@/lib/report";
import { PageHeader, WithReport } from "./page-parts";
import { useShowDetails } from "./use-show-details";

export function ProblemsPage() {
  return <WithReport>{(report) => <ProblemsContent key={report.file.id} report={report} />}</WithReport>;
}

function ProblemsContent({ report }: { report: Report }) {
  const { heading, items, goodNews } = report.problems;
  const wanted = useSearchParams().get("show");
  const [selectedId, setSelectedId] = useState(wanted);
  const { detailsRef, showDetails } = useShowDetails();
  const selected = items.find((item) => item.id === selectedId) ?? items[0];

  return (
    <>
      <PageHeader
        title={heading}
        text={
          selected
            ? `${report.overview.period}. Pick one to see the reason and what to do.`
            : "Add a newer sales file next month to keep an eye on your store."
        }
      />
      {selected && (
        <div className="grid items-start gap-x-10 gap-y-6 lg:grid-cols-[1fr_2fr]">
          <div className="flex flex-col gap-2">
            {items.map((item) => (
              <ProblemButton
                key={item.id}
                problem={item}
                selected={item === selected}
                onSelect={() => {
                  setSelectedId(item.id);
                  showDetails();
                }}
              />
            ))}
            {items.length > 1 && (
              <p className="pt-1 text-[15px] text-muted">Problems can overlap, so do not add the amounts together.</p>
            )}
          </div>
          <div ref={detailsRef} className="min-w-0 scroll-mt-4">
            <ProblemDetails problem={selected} />
          </div>
        </div>
      )}
      {goodNews.length > 0 && (
        <section className="flex flex-col gap-1.5">
          <h2 className="pb-2 text-2xl">What is going well</h2>
          {goodNews.map((item) => (
            <div key={item.title} className="flex flex-wrap gap-x-8 gap-y-0.5 border-t border-line py-3.5">
              <b className="flex-[1_1_260px]">{item.title}</b>
              <span className="flex-[2_1_300px] text-muted">{item.text}</span>
            </div>
          ))}
        </section>
      )}
    </>
  );
}

type ProblemButtonProps = { problem: Problem; selected: boolean; onSelect: () => void };

function ProblemButton({ problem, selected, onSelect }: ProblemButtonProps) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={`flex flex-col gap-0.5 rounded-[10px] px-4 py-3.5 text-left transition-colors ${
        selected ? "bg-brand text-white" : "bg-tint hover:bg-line"
      }`}
    >
      <span className="font-medium">{problem.title}</span>
      <span className="text-[15px] tabular-nums">
        {problem.urgent ? "Urgent" : "Needs attention"}
        {problem.worth && `, about ${problem.worth} a month`}
      </span>
    </button>
  );
}

function ProblemDetails({ problem }: { problem: Problem }) {
  const decision = new URLSearchParams(problem.decision);
  const tryIt = problem.tryIt && new URLSearchParams();
  if (problem.tryIt && tryIt) {
    if (problem.tryIt.productId) tryIt.set("product", problem.tryIt.productId);
    for (const [key, value] of Object.entries(problem.tryIt.changes)) tryIt.set(key, String(value));
  }

  return (
    <article aria-live="polite" className="flex min-w-0 flex-col gap-6 rounded-2xl border border-line-strong p-[clamp(18px,2.4vw,28px)]">
      <div className="flex flex-col gap-2">
        <h2 className="text-2xl">{problem.title}</h2>
        <p>{problem.summary}</p>
      </div>
      {problem.worth && (
        <div>
          <div className="text-muted">Fixing it is worth about</div>
          <div className="text-[clamp(24px,2.7vw,36px)] leading-[1.2] font-semibold tracking-[-0.035em] tabular-nums">
            {problem.worth} a month
          </div>
        </div>
      )}
      <div className="flex flex-col gap-2">
        <h3>Why it happened</h3>
        <ul className="list-disc pl-5">
          {problem.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      </div>
      <div className="flex flex-col gap-2">
        <h3>What to do</h3>
        <ol className="list-decimal pl-5">
          {problem.steps.map((step) => (
            <li key={step} className="py-0.5">
              {step}
            </li>
          ))}
        </ol>
      </div>
      <div className="flex flex-wrap gap-2.5">
        <Link href={`/dashboard/decisions?${decision}`} className={buttonClass()}>
          Write down my decision
        </Link>
        {tryIt && (
          <Link href={`/dashboard/what-if?${tryIt}`} className={buttonClass("soft")}>
            Try it first
          </Link>
        )}
      </div>
      {(problem.sure || problem.assumes) && (
        <p className="text-[15px] text-muted">
          {problem.sure && `How sure we are: ${problem.sure}. `}
          {problem.assumes}
        </p>
      )}
    </article>
  );
}
