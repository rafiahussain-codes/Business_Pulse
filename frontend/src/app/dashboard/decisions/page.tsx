import type { Metadata } from "next";
import { Suspense } from "react";
import { DecisionsPage } from "@/components/dashboard/decisions-page";

export const metadata: Metadata = { title: "Decisions" };

export default function Page() {
  return (
    <Suspense>
      <DecisionsPage />
    </Suspense>
  );
}
