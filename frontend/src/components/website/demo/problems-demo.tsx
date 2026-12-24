"use client";

import { useState } from "react";
import { Button, ToggleButton } from "@/components/ui/button";
import { PROBLEMS } from "@/content/demo";
import { formatNumber } from "@/lib/format";

export function ProblemsDemo() {
  const [selected, setSelected] = useState(0);
  const [toDo, setToDo] = useState<number[]>([]);
  const problem = PROBLEMS[selected];
  const isOnList = toDo.includes(selected);

  function toggleToDo() {
    setToDo(isOnList ? toDo.filter((index) => index !== selected) : [...toDo, selected]);
  }

  return (
    <div className="grid items-start gap-x-11 gap-y-7 md:grid-cols-[1fr_2fr]">
      <div className="flex flex-col gap-2">
        <h3 className="pb-2 text-2xl">Four things to fix</h3>
        {PROBLEMS.map((item, index) => (
          <ToggleButton key={item.title} selected={index === selected} onClick={() => setSelected(index)} className="py-3.5 text-left">
            {toDo.includes(index) ? "✓ " : ""}
            {item.title}
          </ToggleButton>
        ))}
      </div>
      <div aria-live="polite" className="flex flex-col gap-4 rounded-2xl bg-tint p-[clamp(20px,3vw,34px)]">
        <div>
          <div className="text-muted">Worth about, each month</div>
          <div className="text-[clamp(34px,4.4vw,52px)] leading-[1.1] font-semibold tracking-[-0.04em] tabular-nums">
            PKR {formatNumber(problem.monthlyValue)}
          </div>
        </div>
        <p>
          <b>Why:</b> {problem.why}
        </p>
        <p>
          <b>What to do:</b> {problem.action}
        </p>
        <div>
          <Button onClick={toggleToDo} aria-pressed={isOnList}>
            {isOnList ? "On my to-do list, undo" : "Add to my to-do list"}
          </Button>
        </div>
        <p className="text-[15px] text-muted">
          {toDo.length ? `${toDo.length} of ${PROBLEMS.length} on your to-do list` : "Your to-do list is empty"}
        </p>
      </div>
    </div>
  );
}
