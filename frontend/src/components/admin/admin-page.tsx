"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ToggleButton } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import {
  ActivityTable,
  number,
  SignInsTable,
  TokensTables,
  UsersTable,
  type Account,
  type Event,
} from "./admin-tables";

type Overview = {
  totals: {
    users: number;
    confirmed: number;
    newThisWeek: number;
    activeThisWeek: number;
    failedSignInsThisWeek: number;
    files: number;
    decisions: number;
    questions: number;
    inputTokens: number;
    outputTokens: number;
  };
  users: Account[];
  signIns: Event[];
  questions: Event[];
  activity: Event[];
};

const TABS = ["Overview", "Users", "Sign-ins", "AI tokens", "Activity log"] as const;
type Tab = (typeof TABS)[number];

function Figures({ totals }: { totals: Overview["totals"] }) {
  const figures: [string, number][] = [
    ["Registered accounts", totals.users],
    ["Email confirmed", totals.confirmed],
    ["New this week", totals.newThisWeek],
    ["Signed in this week", totals.activeThisWeek],
    ["Failed sign-ins this week", totals.failedSignInsThisWeek],
    ["Sales files", totals.files],
    ["Saved decisions", totals.decisions],
    ["Questions asked", totals.questions],
    ["AI input tokens", totals.inputTokens],
    ["AI output tokens", totals.outputTokens],
  ];
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
      {figures.map(([label, value]) => (
        <div key={label} className="rounded-2xl bg-tint px-4 py-3.5">
          <dt className="text-[15px] text-muted">{label}</dt>
          <dd className="text-3xl font-bold">{number(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

/** The owner's panel. The backend refuses anyone who is not an administrator. */
export function AdminPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("Overview");

  useEffect(() => {
    api<Overview>("admin/overview")
      .then(setData)
      .catch((problem) => {
        if (problem instanceof ApiError && problem.status === 401) {
          // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load clears old data.
          window.location.assign("/signin");
          return;
        }
        setError(problem instanceof Error ? problem.message : "Please try again.");
      });
  }, []);

  return (
    <main className="mx-auto flex w-full max-w-[1100px] flex-col gap-6 px-5 py-8">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h1 className="text-[34px]">Admin</h1>
        <Link href="/dashboard" className="font-medium text-brand">
          Back to my dashboard
        </Link>
      </div>
      {error && (
        <p role="alert" className="font-medium text-bad">
          {error}
        </p>
      )}
      {!data && !error && <p className="text-muted">Loading…</p>}
      {data && (
        <>
          <div role="group" aria-label="Admin sections" className="flex flex-wrap gap-2">
            {TABS.map((name) => (
              <ToggleButton key={name} selected={tab === name} onClick={() => setTab(name)}>
                {name}
              </ToggleButton>
            ))}
          </div>
          {tab === "Overview" && (
            <>
              <Figures totals={data.totals} />
              <h2 className="text-2xl">Latest activity</h2>
              <ActivityTable events={data.activity.slice(0, 10)} />
            </>
          )}
          {tab === "Users" && <UsersTable users={data.users} />}
          {tab === "Sign-ins" && <SignInsTable events={data.signIns} />}
          {tab === "AI tokens" && <TokensTables users={data.users} questions={data.questions} />}
          {tab === "Activity log" && <ActivityTable events={data.activity} />}
          <p className="text-[15px] text-muted">
            Lists show the newest 200 lines. The log keeps 90 days and starts from when it was added.
          </p>
        </>
      )}
    </main>
  );
}
