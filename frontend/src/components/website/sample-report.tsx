"use client";

import { useState } from "react";
import { ToggleButton } from "@/components/ui/button";
import { QUESTIONS, SAMPLE_STORES } from "@/content/website";

/** What happened in a growing and a falling sample store, and three questions to ask about it. */
export function SampleReport() {
  const [storeIndex, setStoreIndex] = useState(0);
  const [questionIndex, setQuestionIndex] = useState(0);
  const store = SAMPLE_STORES[storeIndex];
  const answer = store.answers[questionIndex];

  function chooseStore(index: number) {
    setStoreIndex(index);
    setQuestionIndex(0);
  }

  return (
    <div>
      <div role="group" aria-label="Sample stores" className="flex flex-wrap gap-2 pb-3">
        {SAMPLE_STORES.map((item, index) => (
          <ToggleButton key={item.label} idle="outline" selected={index === storeIndex} onClick={() => chooseStore(index)}>
            {item.label}
          </ToggleButton>
        ))}
      </div>
      <div className="rounded-[18px] bg-white p-[clamp(18px,2.4vw,26px)] shadow-window">
        <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 pb-3">
          <b className="text-[19px]">Business report</b>
          <span className="text-[15px] text-muted">Sample store, Sep to Nov 2026</span>
        </div>
        <p className="text-[clamp(24px,2.5vw,30px)] leading-[1.15] font-semibold tracking-[-0.03em]">{store.headline}</p>
        <p className="pt-2 pb-2.5 text-[14px] text-muted">Compared with {store.comparedWith}</p>
        <ChangeBar label="Sales" change={store.salesChange} color="bg-brand" />
        <ChangeBar label="Profit" change={store.profitChange} color="bg-brand-light" />
        <p className="rounded-[10px] bg-tint px-3 py-2 text-base">
          From every 100 rupees sold this store keeps <b>{store.kept}</b>. It was {store.keptBefore}.
        </p>
        <div role="group" aria-label="Questions about this store" className="flex flex-wrap gap-2 pt-3">
          {QUESTIONS.map((question, index) => (
            <ToggleButton key={question} selected={index === questionIndex} onClick={() => setQuestionIndex(index)}>
              {question}
            </ToggleButton>
          ))}
        </div>
        <div aria-live="polite" className="min-h-[108px] pt-3">
          <p className="font-semibold">{answer.headline}</p>
          <p className="text-base text-muted">{answer.detail}</p>
        </div>
      </div>
    </div>
  );
}

/** The bar before the change is three quarters of the track, so a rise has room to show. */
function ChangeBar({ label, change, color }: { label: string; change: number; color: string }) {
  return (
    <div className="pb-2.5">
      <div className="flex justify-between text-base">
        <span>{label}</span>
        <b className={change > 0 ? "text-good" : "text-bad"}>
          {change > 0 ? "+" : ""}
          {change}%
        </b>
      </div>
      <div aria-hidden="true" className="rounded-full bg-tint">
        <div className={`h-3 origin-left animate-grow rounded-full transition-[width] duration-700 ${color}`} style={{ width: `${(100 + change) * 0.75}%` }} />
      </div>
    </div>
  );
}
