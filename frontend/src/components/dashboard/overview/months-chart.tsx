"use client";

import { useState } from "react";
import { formatNumber } from "@/lib/format";
import type { Month } from "@/lib/report";

type MonthsChartProps = { months: Month[]; notes: string[]; currency: string };

function profitText(profit: number, currency: string): string {
  return profit < 0 ? `Loss ${currency} ${formatNumber(-profit)}` : `Profit ${currency} ${formatNumber(profit)}`;
}

export function MonthsChart({ months, notes, currency }: MonthsChartProps) {
  const [selected, setSelected] = useState(months.length - 1);
  const month = months[selected];
  const hasProfit = month.profit !== null;
  const top = Math.max(...months.map((item) => item.sales), 1) * 1.05;
  const height = (value: number) => `${((Math.max(value, 0) / top) * 100).toFixed(1)}%`;

  return (
    <section className="flex min-w-0 flex-col gap-3.5">
      <h2 className="text-2xl">{hasProfit ? "Sales and profit by month" : "Sales by month"}</h2>
      <div aria-live="polite" className="flex flex-wrap gap-x-[22px] gap-y-0.5 tabular-nums">
        <b>
          {month.name}
          {!month.complete && " (not complete)"}
        </b>
        <LegendItem color="bg-brand-light" label={`Sales ${currency} ${formatNumber(month.sales)}`} />
        {month.profit !== null && <LegendItem color="bg-brand" label={profitText(month.profit, currency)} />}
      </div>
      <div>
        <div className="flex h-[220px] gap-0.5 sm:gap-[3px]">
          {months.map((item, index) => (
            <button
              key={item.name}
              type="button"
              onClick={() => setSelected(index)}
              onMouseEnter={() => setSelected(index)}
              onFocus={() => setSelected(index)}
              aria-label={`${item.name}, sales ${formatNumber(item.sales)}${
                item.profit === null ? "" : `, ${profitText(item.profit, currency)}`
              }`}
              className={`relative min-w-0 flex-1 rounded-md ${index === selected ? "bg-line" : ""} ${
                item.complete ? "" : "opacity-50"
              }`}
            >
              <span className="absolute inset-x-px bottom-0 rounded-t bg-brand-light" style={{ height: height(item.sales) }} />
              {item.profit !== null && (
                <span className="absolute inset-x-px bottom-0 bg-brand" style={{ height: height(item.profit) }} />
              )}
            </button>
          ))}
        </div>
        <div className="flex justify-between pt-1.5 text-[15px] text-muted">
          <span>{months[0].name}</span>
          {months.length > 1 && <span>{months[months.length - 1].name}</span>}
        </div>
      </div>
      {notes.map((note) => (
        <p key={note}>{note}</p>
      ))}
    </section>
  );
}

function LegendItem({ color, label }: { color: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <i className={`size-[11px] shrink-0 rounded-[3px] ${color}`} />
      {label}
    </span>
  );
}
