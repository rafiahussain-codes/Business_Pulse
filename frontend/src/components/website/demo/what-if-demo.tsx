"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import sample from "@/data/sample-store.json";
import { formatChange, formatNumber } from "@/lib/format";
import { NO_CHANGES, profitAfter, type Changes } from "@/lib/what-if";

const SLIDERS: { key: keyof Changes; label: string }[] = [
  { key: "price", label: "Price" },
  { key: "quantity", label: "Items sold" },
  { key: "cost", label: "Product cost" },
];

const PROFIT_TODAY = profitAfter(sample.recentMonth, NO_CHANGES);

function compareWithToday(difference: number): string {
  if (Math.abs(difference) < 1) return "This is today. Move a slider.";
  return `PKR ${formatNumber(Math.abs(difference))} ${difference > 0 ? "more" : "less"} than today`;
}

export function WhatIfDemo() {
  const [changes, setChanges] = useState(NO_CHANGES);
  const profit = profitAfter(sample.recentMonth, changes);

  return (
    <div className="grid gap-x-14 gap-y-[30px] md:grid-cols-2">
      <div className="flex flex-col gap-3.5">
        <h3 className="text-2xl">Try it before you do it</h3>
        {SLIDERS.map(({ key, label }) => (
          <label key={key} className="font-medium">
            <span className="flex justify-between">
              <span>{label}</span>
              <span className="tabular-nums">{formatChange(changes[key])}</span>
            </span>
            <input
              type="range"
              min={-20}
              max={20}
              value={changes[key]}
              onChange={(event) => setChanges({ ...changes, [key]: Number(event.target.value) })}
              className="h-[46px] w-full"
            />
          </label>
        ))}
        <div>
          <Button variant="soft" onClick={() => setChanges(NO_CHANGES)}>
            Reset
          </Button>
        </div>
      </div>
      <div aria-live="polite" className="flex flex-col justify-center gap-3 rounded-2xl bg-brand p-[clamp(22px,3vw,36px)] text-white">
        <div>You would keep, in one month</div>
        <div className="text-[clamp(36px,5vw,58px)] leading-[1.05] font-semibold tracking-[-0.04em] tabular-nums">
          PKR {formatNumber(profit)}
        </div>
        <p className="text-[19px]">{compareWithToday(profit - PROFIT_TODAY)}</p>
        <p className="text-[15px]">
          Based on the sample store’s last three months. It is a calculation, not a forecast.
        </p>
      </div>
    </div>
  );
}
