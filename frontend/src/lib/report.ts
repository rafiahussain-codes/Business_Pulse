/** Shapes sent by the Python API (backend/report.py). Every figure and sentence is written there. */

export type Tone = "good" | "bad" | "neutral";
export type Figure = { label: string; value: string; note: string; tone: Tone };
export type Month = { name: string; sales: number; profit: number | null; complete: boolean };
export type Reasons = { title: string; text: string; items: { label: string; points: number }[] };
export type TableRow = {
  name: string;
  sales: number;
  profit: number | null;
  kept: number | null;
  low: boolean;
  extra: string;
};
export type Table = { title: string; nameLabel: string; extraLabel: string; rows: TableRow[] };

export type Overview = {
  headline: string;
  period: string;
  figures: Figure[];
  totals: string;
  nextStep: { title: string; text: string; problemId: string | null };
  months: { items: Month[]; notes: string[] };
  reasons: Reasons | null;
  productNotes: string[];
  tables: Table[];
  tableNote: string;
};

export type Goal = "profit" | "sales" | "kept";
export type Changes = { price: number; discount: number; quantity: number; cost: number };

export type Problem = {
  id: string;
  title: string;
  urgent: boolean;
  summary: string;
  worth: string | null;
  reasons: string[];
  steps: string[];
  sure: string | null;
  assumes: string | null;
  decision: { title: string; goal: Goal };
  tryIt: { productId: string | null; changes: Partial<Changes> } | null;
};

export type FileCheck = {
  status: "ready" | "sales_only" | "blocked";
  label: string;
  heading: string;
  text: string;
  notes: string[];
  fixes: string[];
  skippable: { count: number; total: number } | null;
};

export type SalesFile = { id: string; name: string; uploadedAt: string; check: FileCheck; current: boolean };

export type Report = {
  currency: string;
  hasCost: boolean;
  overview: Overview;
  problems: { heading: string; items: Problem[]; goodNews: { title: string; text: string }[] };
  whatIf: { period: string; products: { id: string; name: string }[] } | null;
  file: { id: string; name: string; check: FileCheck };
  questions: string[];
};

export type OneMonth = { sales: number; cost: number; profit: number; kept: number | null };
export type WhatIfResult = { today: OneMonth; after: OneMonth; difference: number; sentence: string };

export type Decision = {
  id: string;
  title: string;
  writtenOn: string;
  goal: string;
  before: string;
  after: string;
  result: string;
  tone: Tone;
  note: string;
};
