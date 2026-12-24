"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { api, sendJson } from "@/lib/api";
import type { Decision, Goal, Report } from "@/lib/report";
import { FIELD } from "./form-styles";
import { TONE_TEXT } from "./overview/key-figures";
import { PageHeader, WithReport } from "./page-parts";

const GOALS: { value: Goal; label: string; needsCost: boolean }[] = [
  { value: "profit", label: "Profit", needsCost: true },
  { value: "sales", label: "Sales", needsCost: false },
  { value: "kept", label: "Kept from every 100 sold", needsCost: true },
];

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Please try again.";
}

export function DecisionsPage() {
  return <WithReport>{(report) => <DecisionsContent key={report.file.id} report={report} />}</WithReport>;
}

function DecisionsContent({ report }: { report: Report }) {
  const [decisions, setDecisions] = useState<Decision[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    api<Decision[]>("decisions").then(
      (list) => current && setDecisions(list),
      (problem) => current && setError(messageOf(problem)),
    );
    return () => {
      current = false;
    };
  }, []);

  return (
    <>
      <PageHeader
        title="Did your decisions work?"
        text="Write down what you change. We compare the results when you add a newer sales file."
      />
      <div className="grid items-start gap-x-[52px] gap-y-8 xl:grid-cols-[3fr_2fr]">
        <section aria-live="polite" className="order-last flex min-w-0 flex-col xl:order-first">
          {error && <p className="font-medium text-bad">{error}</p>}
          {!decisions && !error && <p className="text-muted">Loading your decisions…</p>}
          {decisions?.length === 0 && (
            <p className="border-t border-line-strong py-5 text-muted">
              Nothing written down yet. Your first decision will show here.
            </p>
          )}
          {decisions?.map((decision) => <DecisionCard key={decision.id} decision={decision} />)}
          {!!decisions?.length && (
            <p className="text-[15px] text-muted">
              Amounts are for one month, adjusted to the same number of days before and after.
            </p>
          )}
        </section>
        <DecisionForm hasCost={report.hasCost} onSaved={setDecisions} />
      </div>
    </>
  );
}

function DecisionCard({ decision }: { decision: Decision }) {
  return (
    <article className="flex flex-col gap-2.5 border-t border-line-strong pt-5 pb-6">
      <div className="flex flex-wrap items-baseline justify-between gap-x-5 gap-y-1">
        <h2 className="min-w-0 text-2xl wrap-anywhere">{decision.title}</h2>
        <b className={TONE_TEXT[decision.tone]}>{decision.result}</b>
      </div>
      <p className="text-muted">
        {decision.writtenOn}. Goal: {decision.goal}.
      </p>
      <dl className="flex flex-wrap gap-x-11 gap-y-2 tabular-nums">
        {[
          { label: "Before", value: decision.before },
          { label: "After", value: decision.after },
        ].map(({ label, value }) => (
          <div key={label}>
            <dt className="text-muted">{label}</dt>
            <dd className="text-[clamp(24px,2.7vw,36px)] leading-[1.2] font-semibold tracking-[-0.035em]">{value}</dd>
          </div>
        ))}
      </dl>
      <p>{decision.note}</p>
    </article>
  );
}

type DecisionFormProps = { hasCost: boolean; onSaved: (decisions: Decision[]) => void };

function DecisionForm({ hasCost, onSaved }: DecisionFormProps) {
  const params = useSearchParams();
  const goals = GOALS.filter((goal) => hasCost || !goal.needsCost);
  const [title, setTitle] = useState(params.get("title") ?? "");
  const [goal, setGoal] = useState<Goal>(goals.find((item) => item.value === params.get("goal"))?.value ?? goals[0].value);
  const [changePct, setChangePct] = useState(10);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [saving, setSaving] = useState(false);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!title.trim()) {
      setMessage({ text: "Write what you will change.", ok: false });
      return;
    }
    setSaving(true);
    try {
      onSaved(await sendJson<Decision[]>("decisions", { title, goal, changePct }));
      setTitle("");
      setMessage({ text: "Saved", ok: true });
    } catch (error) {
      setMessage({ text: messageOf(error), ok: false });
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={save} noValidate className="flex min-w-0 flex-col gap-[18px] rounded-2xl border border-line-strong p-[clamp(18px,2.4vw,28px)]">
      <h2 className="text-2xl">New decision</h2>
      <label className="flex flex-col gap-[7px] font-medium">
        What will you change?
        <input
          type="text"
          autoComplete="off"
          maxLength={200}
          value={title}
          onChange={(event) => {
            setTitle(event.target.value);
            setMessage(null);
          }}
          className={FIELD}
        />
      </label>
      <label className="flex flex-col gap-[7px] font-medium">
        What should improve?
        <select value={goal} onChange={(event) => setGoal(event.target.value as Goal)} className={FIELD}>
          {goals.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col font-medium">
        <span>By how much? ({changePct}%)</span>
        <input
          type="range"
          min={1}
          max={50}
          value={changePct}
          onChange={(event) => setChangePct(Number(event.target.value))}
          className="h-[46px] w-full"
        />
      </label>
      <Button type="submit" disabled={saving}>
        {saving ? "Saving…" : "Save decision"}
      </Button>
      <p role="status" className={`font-medium empty:hidden ${message?.ok ? "text-good" : "text-bad"}`}>
        {message?.text}
      </p>
      <p className="text-[15px] text-muted">You can check the result after 30 days of new orders.</p>
    </form>
  );
}
