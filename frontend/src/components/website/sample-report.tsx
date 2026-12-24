"use client";

import { useState } from "react";
import { AccordionItem } from "@/components/ui/accordion-item";
import { ToggleButton } from "@/components/ui/button";
import { QUESTIONS, SAMPLE_STORES } from "@/content/website";

/** The four questions, answered for a growing and a falling sample store. */
export function SampleReport() {
  const [storeIndex, setStoreIndex] = useState(0);
  const [openIndex, setOpenIndex] = useState<number | null>(0);
  const store = SAMPLE_STORES[storeIndex];

  function chooseStore(index: number) {
    setStoreIndex(index);
    setOpenIndex(0);
  }

  return (
    <div>
      <div role="group" aria-label="Sample stores" className="flex flex-wrap gap-2 pb-3.5">
        {SAMPLE_STORES.map((item, index) => (
          <ToggleButton key={item.label} idle="outline" selected={index === storeIndex} onClick={() => chooseStore(index)}>
            {item.label}
          </ToggleButton>
        ))}
      </div>
      <div className="rounded-[18px] bg-white p-[clamp(18px,2.4vw,28px)] shadow-window">
        <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 pb-3.5">
          <b className="text-[19px]">Business report</b>
          <span className="text-[15px] text-muted">Sample store, Sep to Nov 2026</span>
        </div>
        {QUESTIONS.map((question, index) => (
          <AccordionItem
            key={question}
            title={question}
            open={index === openIndex}
            onToggle={() => setOpenIndex(index === openIndex ? null : index)}
            className="border-line"
          >
            <p className="text-[clamp(26px,2.8vw,34px)] leading-[1.15] font-semibold tracking-[-0.03em]">
              {store.answers[index].headline}
            </p>
            <p className="pt-2 text-muted">{store.answers[index].detail}</p>
          </AccordionItem>
        ))}
      </div>
    </div>
  );
}
