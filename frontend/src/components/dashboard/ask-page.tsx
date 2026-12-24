"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { sendJson } from "@/lib/api";
import type { Report } from "@/lib/report";
import { FIELD } from "./form-styles";
import { PageHeader, WithReport } from "./page-parts";

type Exchange = { question: string; answer: string };

export function AskPage() {
  return <WithReport>{(report) => <AskContent key={report.file.id} report={report} />}</WithReport>;
}

function AskContent({ report }: { report: Report }) {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [question, setQuestion] = useState("");
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(false);
  const asked = new Set(exchanges.map((item) => item.question));

  async function ask(text: string) {
    const wanted = text.trim();
    if (!wanted || waiting) return;
    setWaiting(true);
    setError("");
    try {
      const { answer } = await sendJson<{ answer: string }>("ask", { question: wanted });
      setExchanges((list) => [...list, { question: wanted, answer }]);
      setQuestion("");
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Please try again.");
    } finally {
      setWaiting(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }

  return (
    <>
      <PageHeader title="Ask about your business" text="Answers use only the results of your own file" />
      <div aria-live="polite" className="flex max-w-[760px] flex-col gap-[26px] empty:hidden">
        {exchanges.map((item, index) => (
          <div key={index} className="flex flex-col gap-2">
            <b className="max-w-full self-start rounded-[10px] bg-tint px-3.5 py-2 wrap-anywhere">{item.question}</b>
            <p className="text-[19px]">{item.answer}</p>
          </div>
        ))}
      </div>
      <div className="flex max-w-[760px] flex-col gap-3.5">
        <div className="flex flex-wrap gap-2">
          {report.questions
            .filter((item) => !asked.has(item))
            .map((item) => (
              <Button key={item} variant="soft" onClick={() => void ask(item)} className="text-left">
                {item}
              </Button>
            ))}
        </div>
        <form onSubmit={submit} className="flex flex-wrap gap-2.5">
          <input
            type="text"
            autoComplete="off"
            maxLength={300}
            aria-label="Your question"
            placeholder={report.questions[0]}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            className={`${FIELD} min-w-0 flex-[1_1_260px]`}
          />
          <Button type="submit" disabled={waiting}>
            Ask
          </Button>
        </form>
        {error && <p role="alert" className="font-medium text-bad">{error}</p>}
      </div>
    </>
  );
}
