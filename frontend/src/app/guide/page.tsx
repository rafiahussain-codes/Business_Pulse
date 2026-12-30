import type { Metadata } from "next";
import Link from "next/link";
import { buttonClass } from "@/components/ui/button";

export const metadata: Metadata = { title: "How to make your sales file | Selnum" };

const COLUMNS = [
  ["order_id", "Your order number. An order with two products has two rows with the same number.", "1001"],
  ["order_date", "The day of the order: year, month, day.", "2026-11-03"],
  ["product_id", "Your own short code for the product. Use the same code every time.", "KUR-01"],
  ["product_name", "The product's name.", "Printed Kurti"],
  ["category", "The group it belongs to.", "Women"],
  ["quantity", "How many pieces.", "2"],
  ["unit_price", "Selling price of one piece, numbers only.", "1800"],
  ["unit_cost", "What one piece costs you. Without it, profit is not shown.", "1100"],
  ["discount_pct", "Discount in percent. Write 0 if there was none.", "10"],
  ["order_status", "delivered, completed, shipped, pending, cancelled or returned.", "delivered"],
];

export default function GuidePage() {
  return (
    <main className="mx-auto flex w-full max-w-[860px] flex-col gap-7 px-5 py-10">
      <Link href="/" className="text-xl font-bold tracking-[-0.02em]">
        Selnum
      </Link>
      <h1 className="text-[36px]">How to make your sales file</h1>

      <ol className="flex list-decimal flex-col gap-1.5 pl-5">
        <li>Download the empty format and open it in Excel or Google Sheets.</li>
        <li>Delete the three example rows and add your orders, one row for each product in an order.</li>
        <li>Save it as CSV. In Excel choose File, Save As, then “CSV UTF-8”.</li>
        <li>Upload it on the home page.</li>
      </ol>

      <div className="flex flex-wrap gap-3">
        <a href="/selnum-template.csv" download className={buttonClass()}>
          Download the empty format
        </a>
        <a href="/selnum-sample-store.csv" download className={buttonClass("soft")}>
          Download an example store
        </a>
      </div>

      <div className="overflow-x-auto rounded-2xl border border-line-strong">
        <table className="w-full min-w-[560px] text-left text-[15px]">
          <thead className="bg-tint">
            <tr>
              <th scope="col" className="px-4 py-3 font-medium">Column</th>
              <th scope="col" className="px-4 py-3 font-medium">What to write</th>
              <th scope="col" className="px-4 py-3 font-medium">Example</th>
            </tr>
          </thead>
          <tbody>
            {COLUMNS.map(([name, meaning, example]) => (
              <tr key={name} className="border-t border-line align-top">
                <th scope="row" className="px-4 py-3 font-medium">{name}</th>
                <td className="px-4 py-3">{meaning}</td>
                <td className="px-4 py-3 whitespace-nowrap">{example}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ul className="flex list-disc flex-col gap-1.5 pl-5 text-muted">
        <li>Only delivered and completed orders count as sales.</li>
        <li>6 to 36 months of orders gives the best results. Up to 5,000 rows.</li>
        <li>Do not add customer names, phone numbers or addresses.</li>
        <li>If Excel changes your dates, set the date column to the format yyyy-mm-dd before saving.</li>
      </ul>
    </main>
  );
}
