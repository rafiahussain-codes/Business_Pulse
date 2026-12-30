import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { checkCsv, isCsvName, parseRows } from "../src/lib/check-csv.ts";

const HEADER = "order_id,order_date,product_name,quantity,unit_price,unit_cost,discount,order_status";
const readDataset = (name: string) =>
  readFileSync(new URL(`../../test_datasets/${name}.csv`, import.meta.url), "utf8");

test("finds every column and row in the sample store file", () => {
  assert.deepEqual(checkCsv(readDataset("noor_threads_sales")), { rowCount: 2937, missingColumns: [] });
});

test("names the missing product cost column", () => {
  assert.deepEqual(checkCsv(readDataset("agent_missing_unit_cost")).missingColumns, ["Product cost"]);
});

test("recognises Shopify column names", () => {
  const shopify = "Name,Created at,Lineitem name,Lineitem quantity,Lineitem price,Discount Amount,Fulfillment Status";
  assert.deepEqual(checkCsv(shopify).missingColumns, ["Product cost"]);
});

test("keeps commas, quotes and line breaks inside quoted values", () => {
  assert.deepEqual(parseRows('name,note\n"Shirt, blue","He said ""ok""\nthen left"\n'), [
    ["name", "note"],
    ["Shirt, blue", 'He said "ok"\nthen left'],
  ]);
});

test("reads semicolon files, Windows line endings and a byte order mark", () => {
  const text = `\uFEFF${HEADER.replaceAll(",", ";")}\r\n1;2026-01-01;Shirt;1;100;50;0;completed\r\n\r\n`;
  assert.deepEqual(checkCsv(text), { rowCount: 1, missingColumns: [] });
});

test("an empty file has no rows and misses every column", () => {
  const result = checkCsv("");
  assert.equal(result.rowCount, 0);
  assert.equal(result.missingColumns.length, 8);
});

test("accepts only CSV file names", () => {
  assert.equal(isCsvName("Sales.CSV"), true);
  assert.equal(isCsvName("sales.xlsx"), false);
});

test("the format offered for download has every column the quick check looks for", async () => {
  const { readFile } = await import("node:fs/promises");
  const template = await readFile(new URL("../public/selnum-template.csv", import.meta.url), "utf8");
  assert.deepEqual(checkCsv(template), { rowCount: 3, missingColumns: [] });
});
