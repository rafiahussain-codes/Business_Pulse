"use client";

import { useState } from "react";
import { Button, ToggleButton } from "@/components/ui/button";
import { formatNumber } from "@/lib/format";
import type { Table } from "@/lib/report";

const SHORT_LIST = 5;

type EarningsTableProps = { tables: Table[]; notes: string[]; footnote: string; hasCost: boolean };

export function EarningsTable({ tables, notes, footnote, hasCost }: EarningsTableProps) {
  const [title, setTitle] = useState(tables[0].title);
  const [showAll, setShowAll] = useState(false);
  const table = tables.find((item) => item.title === title) ?? tables[0];
  const rows = showAll ? table.rows : table.rows.slice(0, SHORT_LIST);
  const headings = [
    table.nameLabel,
    "Sales",
    ...(hasCost ? ["Profit", "Kept from every 100"] : []),
    table.extraLabel,
  ];

  return (
    <section className="flex min-w-0 flex-col gap-3.5">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <h2 className="text-2xl">{hasCost ? "What earns your money" : "What brings in your sales"}</h2>
        <div role="group" aria-label="Show by" className="flex flex-wrap gap-1.5">
          {tables.map((item) => (
            <ToggleButton
              key={item.title}
              selected={item.title === table.title}
              onClick={() => {
                setTitle(item.title);
                setShowAll(false);
              }}
            >
              {item.title}
            </ToggleButton>
          ))}
        </div>
      </div>
      {table.title === "Products" && notes.map((note) => <p key={note}>{note}</p>)}
      <div className="overflow-x-auto">
        <table className={`w-full tabular-nums ${hasCost ? "min-w-[560px]" : ""}`}>
          <thead>
            <tr className="border-b border-line text-[15px] whitespace-nowrap text-muted">
              {headings.map((heading, index) => (
                <th key={heading} scope="col" className={`py-3 font-medium ${index ? "px-2.5 text-right" : "text-left"}`}>
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={`${row.name}-${index}`} className="border-b border-line text-right last:border-b-0">
                <th scope="row" className="py-3 text-left font-medium">
                  {row.name}
                </th>
                <td className="px-2.5">{formatNumber(row.sales)}</td>
                {hasCost && (
                  <>
                    <td className="px-2.5">{row.profit === null ? "" : formatNumber(row.profit)}</td>
                    <td className={`px-2.5 ${row.low ? "font-medium text-bad" : ""}`}>{row.kept?.toFixed(1)}</td>
                  </>
                )}
                <td className="px-2.5">{row.extra}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-[15px] text-muted">{footnote}</p>
      {table.rows.length > SHORT_LIST && (
        <div>
          <Button variant="soft" onClick={() => setShowAll(!showAll)}>
            {showAll ? `Show the top ${SHORT_LIST}` : `Show all ${table.rows.length} ${table.title.toLowerCase()}`}
          </Button>
        </div>
      )}
    </section>
  );
}
