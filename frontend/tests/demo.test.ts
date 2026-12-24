import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { findSampleAnswer, KEY_FIGURES, SAMPLE_ANSWERS } from "../src/content/demo.ts";
import { formatChange, formatMonth, formatNumber } from "../src/lib/format.ts";
import { NO_CHANGES, profitAfter } from "../src/lib/what-if.ts";

const sample = JSON.parse(readFileSync(new URL("../src/data/sample-store.json", import.meta.url), "utf8"));

test("the demo shows the same sales and profit on Overview and What if", () => {
  assert.equal(KEY_FIGURES[0].value, formatNumber(sample.recentMonth.sales));
  assert.equal(KEY_FIGURES[1].value, formatNumber(profitAfter(sample.recentMonth, NO_CHANGES)));
});

test("price, cost and quantity change the profit as expected", () => {
  const month = { sales: 1000, productCost: 600 };
  assert.equal(Math.round(profitAfter(month, { price: 10, quantity: 0, cost: 0 })), 500);
  assert.equal(Math.round(profitAfter(month, { price: 0, quantity: 10, cost: 0 })), 440);
  assert.equal(profitAfter(month, { price: 0, quantity: 0, cost: -10 }), 460);
});

test("every suggested question gets its own answer", () => {
  for (const item of SAMPLE_ANSWERS) assert.equal(findSampleAnswer(item.question), item.answer);
});

test("free text finds the right topic, and unknown topics say so", () => {
  assert.match(findSampleAnswer("which channel has returns"), /Instagram/);
  assert.match(findSampleAnswer("weather tomorrow"), /cannot answer/);
  assert.match(findSampleAnswer("  "), /Type a question/);
});

test("formats months and changes", () => {
  assert.equal(formatMonth("2026-11"), "Nov 2026");
  assert.deepEqual([formatChange(5), formatChange(0), formatChange(-5)], ["+5%", "0%", "-5%"]);
});
