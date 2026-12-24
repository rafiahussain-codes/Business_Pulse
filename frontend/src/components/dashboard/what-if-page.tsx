"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { sendJson } from "@/lib/api";
import { formatChange, formatNumber } from "@/lib/format";
import type { Changes, Report, WhatIfResult } from "@/lib/report";
import { FIELD } from "./form-styles";
import { PageHeader, WithReport } from "./page-parts";

const WAIT_MS = 200;
const NO_CHANGES: Changes = { price: 0, discount: 0, quantity: 0, cost: 0 };
/** The same limits as LIMITS in backend/what_if.py. */
const SLIDERS: { key: keyof Changes; label: string; limit: number }[] = [
  { key: "price", label: "Price", limit: 20 },
  { key: "discount", label: "Discounts", limit: 100 },
  { key: "quantity", label: "Items sold", limit: 30 },
  { key: "cost", label: "Product cost", limit: 20 },
];

export function WhatIfPage() {
  return (
    <WithReport>
      {(report) =>
        report.whatIf ? (
          <WhatIfContent key={report.file.id} report={report} options={report.whatIf} />
        ) : (
          <PageHeader
            title="Add product costs to try a change"
            text="Your file does not say what you pay for each product, and we never guess a cost. Add a unit_cost column and choose the file again."
          />
        )
      }
    </WithReport>
  );
}

function startingChanges(params: URLSearchParams): Changes {
  const changes = { ...NO_CHANGES };
  for (const { key, limit } of SLIDERS) {
    const value = Math.round(Number(params.get(key)));
    if (Number.isFinite(value)) changes[key] = Math.min(limit, Math.max(-limit, value));
  }
  return changes;
}

type WhatIfContentProps = { report: Report; options: NonNullable<Report["whatIf"]> };

function WhatIfContent({ report, options }: WhatIfContentProps) {
  const params = useSearchParams();
  const [productId, setProductId] = useState(() => {
    const wanted = params.get("product");
    return options.products.some((product) => product.id === wanted) ? (wanted ?? "") : "";
  });
  const [changes, setChanges] = useState(() => startingChanges(params));
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const body = { ...changes, productId: productId || null };
        const next = await sendJson<WhatIfResult>("what-if", body, { signal: controller.signal });
        // Another change may have been made while the answer was on its way.
        if (controller.signal.aborted) return;
        setResult(next);
        setError("");
      } catch (problem) {
        if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : "Please try again.");
      }
    }, WAIT_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [changes, productId]);

  return (
    <>
      <PageHeader
        title="Try a change before you make it"
        text={`Move a slider and see how one month like ${options.period} would look`}
      />
      <div className="grid gap-x-[52px] gap-y-[30px] lg:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-4">
          <label className="flex flex-col gap-[7px] font-medium">
            Change this for
            <select value={productId} onChange={(event) => setProductId(event.target.value)} className={FIELD}>
              <option value="">Whole store</option>
              {options.products.map((product) => (
                <option key={product.id} value={product.id}>
                  {product.name}
                </option>
              ))}
            </select>
          </label>
          {SLIDERS.map(({ key, label, limit }) => (
            <label key={key} className="font-medium">
              <span className="flex justify-between">
                <span>{label}</span>
                <span className="tabular-nums">{formatChange(changes[key])}</span>
              </span>
              <input
                type="range"
                min={-limit}
                max={limit}
                value={changes[key]}
                onChange={(event) => setChanges({ ...changes, [key]: Number(event.target.value) })}
                className="h-[46px] w-full"
              />
            </label>
          ))}
          <div>
            <Button variant="soft" onClick={() => setChanges(NO_CHANGES)}>
              Back to today
            </Button>
          </div>
        </div>
        <div aria-live="polite" className="flex min-w-0 flex-col gap-[22px]">
          {error && <p className="font-medium text-bad">{error}</p>}
          {result ? (
            <Result result={result} currency={report.currency} />
          ) : (
            !error && <p className="text-muted">Calculating…</p>
          )}
          <p className="text-[15px] text-muted">
            A calculation from {options.period}, not a forecast. A higher price can mean fewer sales, so move both sliders.
            Profit is sales minus product cost.
          </p>
        </div>
      </div>
    </>
  );
}

function Result({ result: { today, after, sentence }, currency }: { result: WhatIfResult; currency: string }) {
  const lines = [
    { label: "Sales", before: formatNumber(today.sales), now: formatNumber(after.sales) },
    { label: "Product cost", before: formatNumber(today.cost), now: formatNumber(after.cost) },
    { label: "Profit", before: formatNumber(today.profit), now: formatNumber(after.profit) },
    { label: "Kept from every 100", before: today.kept?.toFixed(1), now: after.kept?.toFixed(1) },
  ];
  return (
    <>
      <div className="flex flex-col gap-1.5 rounded-2xl bg-brand p-[clamp(22px,3vw,34px)] text-white">
        <div>{after.profit < 0 ? "Loss in one month" : "Profit in one month"}</div>
        <div className="text-[clamp(34px,4.4vw,54px)] leading-[1.1] font-semibold tracking-[-0.04em] tabular-nums">
          {currency} {formatNumber(Math.abs(after.profit))}
        </div>
        <p className="text-[19px]">{sentence}</p>
      </div>
      <table className="w-full tabular-nums">
        <thead>
          <tr className="border-b border-line text-[15px] text-muted">
            <th scope="col" className="py-3 text-left font-medium">One month, in {currency}</th>
            <th scope="col" className="px-2.5 text-right font-medium">Today</th>
            <th scope="col" className="pl-2.5 text-right font-medium">After</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <tr key={line.label} className="border-b border-line text-right last:border-b-0">
              <th scope="row" className="py-3 text-left font-medium">{line.label}</th>
              <td className="px-2.5">{line.before}</td>
              <td className="pl-2.5">{line.now}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
