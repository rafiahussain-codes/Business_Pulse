"use client";

import { useState } from "react";
import { ToggleButton } from "@/components/ui/button";
import { Container } from "@/components/ui/container";
import { AskDemo } from "./ask-demo";
import { OverviewDemo } from "./overview-demo";
import { ProblemsDemo } from "./problems-demo";
import { WhatIfDemo } from "./what-if-demo";

const SCREENS = [
  { label: "Overview", Screen: OverviewDemo },
  { label: "Problems", Screen: ProblemsDemo },
  { label: "What if", Screen: WhatIfDemo },
  { label: "Ask", Screen: AskDemo },
];

export function DashboardDemo() {
  const [active, setActive] = useState(0);
  const { Screen } = SCREENS[active];

  return (
    <section id="live">
      <Container className="flex flex-col gap-8 py-[clamp(56px,8vw,110px)]">
        <div className="flex max-w-[720px] flex-col gap-3">
          <h2 className="text-[clamp(30px,4vw,50px)]">Look inside the dashboard</h2>
          <p className="text-[19px] text-muted">This is how your dashboard looks, with a sample store. Click anything.</p>
        </div>
        <div className="overflow-hidden rounded-[18px] bg-white shadow-window">
          <div role="group" aria-label="Dashboard screens" className="flex gap-1 overflow-x-auto border-b border-line p-3">
            {SCREENS.map(({ label }, index) => (
              <ToggleButton key={label} selected={index === active} onClick={() => setActive(index)} className="flex-none">
                {label}
              </ToggleButton>
            ))}
          </div>
          <div className="min-h-[500px] p-[clamp(18px,3vw,36px)]">
            <Screen />
          </div>
        </div>
      </Container>
    </section>
  );
}
