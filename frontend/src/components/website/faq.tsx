"use client";

import { useState } from "react";
import { AccordionItem } from "@/components/ui/accordion-item";
import { Container } from "@/components/ui/container";
import { FAQ } from "@/content/website";

export function Faq() {
  const [openIndex, setOpenIndex] = useState<number | null>(0);

  return (
    <section id="faq">
      <Container className="grid gap-x-[72px] gap-y-8 py-[clamp(56px,8vw,104px)] md:grid-cols-[1fr_2fr]">
        <h2 className="text-[clamp(30px,4vw,50px)]">Before you start</h2>
        <div>
          {FAQ.map((item, index) => (
            <AccordionItem
              key={item.question}
              title={item.question}
              open={index === openIndex}
              onToggle={() => setOpenIndex(index === openIndex ? null : index)}
              className="border-line-strong"
            >
              <p className="max-w-[620px] text-muted">{item.answer}</p>
            </AccordionItem>
          ))}
        </div>
      </Container>
    </section>
  );
}
