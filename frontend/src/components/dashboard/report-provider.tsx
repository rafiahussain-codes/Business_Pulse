"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, OfflineError } from "@/lib/api";
import type { Report } from "@/lib/report";
import { loadStore } from "@/lib/store";

type State =
  | { status: "loading" }
  | { status: "empty" }
  | { status: "offline" }
  | { status: "error"; message: string }
  | { status: "ready"; report: Report };

type ReportContextValue = { state: State; reload: () => Promise<void> };

const ReportContext = createContext<ReportContextValue | null>(null);

async function loadReport(): Promise<State> {
  try {
    return { status: "ready", report: await api<Report>("report") };
  } catch (error) {
    if (error instanceof OfflineError) return { status: "offline" };
    if (error instanceof ApiError && error.status === 401) {
      // Not signed in: the dashboard keeps "loading" until the sign-in page opens.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load clears the old user's data.
      window.location.assign("/signin");
      return { status: "loading" };
    }
    if (error instanceof ApiError && error.status === 404) return { status: "empty" };
    return { status: "error", message: error instanceof Error ? error.message : "Please try again." };
  }
}

/** Loads the report once and shares it with every dashboard page. */
export function ReportProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: "loading" });

  const reload = useCallback(async () => setState(await loadReport()), []);

  useEffect(() => {
    void loadStore();
    let current = true;
    void loadReport().then((next) => {
      if (current) setState(next);
    });
    return () => {
      current = false;
    };
  }, []);

  return <ReportContext value={{ state, reload }}>{children}</ReportContext>;
}

export function useReportState(): ReportContextValue {
  const value = useContext(ReportContext);
  if (!value) throw new Error("useReportState needs a ReportProvider above it.");
  return value;
}
