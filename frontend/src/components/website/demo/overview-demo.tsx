"use client";

import { useState } from "react";
import { KEY_FIGURES } from "@/content/demo";
import sample from "@/data/sample-store.json";
import { formatMonth } from "@/lib/format";

const CHART_TOP = Math.max(...sample.months.map((month) => month.sales)) * 1.05;
const barHeight = (value: number) => `${((value / CHART_TOP) * 100).toFixed(1)}%`;
const thousands = (value: number) => `${Math.round(value / 1000)}k`;

export function OverviewDemo() {
  const [selected, setSelected] = useState(sample.months.length - 1);
  const month = sample.months[selected];

  return (
    <div className="flex flex-col gap-[26px]">
      <h3 className="max-w-[640px] text-[clamp(22px,2.6vw,30px)]">
        You keep a third less profit each month than last year
      </h3>
      <dl className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-5">
        {KEY_FIGURES.map((figure) => (
          <div key={figure.label}>
            <dt className="text-[15px] text-muted">{figure.label}</dt>
            <dd className="text-[28px] leading-tight font-semibold tracking-[-0.03em] tabular-nums">{figure.value}</dd>
            <dd className="text-[15px] text-bad">{figure.change}</dd>
          </div>
        ))}
      </dl>
      <div>
        <div className="flex flex-wrap justify-between gap-x-5 gap-y-1.5 pb-2.5 text-[15px]">
          <span className="tabular-nums" aria-live="polite">
            <b>{formatMonth(month.month)}</b>: sold {thousands(month.sales)}, kept {thousands(month.profit)}
          </span>
          <span className="flex gap-4">
            <LegendItem color="bg-brand-light" label="Sold" />
            <LegendItem color="bg-brand" label="Kept" />
          </span>
        </div>
        <div className="flex h-[210px] gap-0.5 sm:gap-1">
          {sample.months.map((item, index) => (
            <button
              key={item.month}
              type="button"
              onClick={() => setSelected(index)}
              onMouseEnter={() => setSelected(index)}
              onFocus={() => setSelected(index)}
              aria-label={`${formatMonth(item.month)}, sold ${thousands(item.sales)}, kept ${thousands(item.profit)}`}
              className={`relative min-w-0 flex-1 rounded-md ${index === selected ? "bg-line" : ""}`}
            >
              <span className="absolute inset-x-0 bottom-0 rounded-t-[5px] bg-brand-light" style={{ height: barHeight(item.sales) }} />
              <span className="absolute inset-x-0 bottom-0 bg-brand" style={{ height: barHeight(item.profit) }} />
            </button>
          ))}
        </div>
        <div className="flex justify-between pt-1.5 text-sm text-muted">
          <span>{formatMonth(sample.months[0].month)}</span>
          <span>{formatMonth(sample.months[sample.months.length - 1].month)}</span>
        </div>
      </div>
    </div>
  );
}

function LegendItem({ color, label }: { color: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <i className={`size-[11px] rounded-[3px] ${color}`} />
      {label}
    </span>
  );
}
