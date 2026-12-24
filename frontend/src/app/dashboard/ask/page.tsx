import type { Metadata } from "next";
import { AskPage } from "@/components/dashboard/ask-page";

export const metadata: Metadata = { title: "Ask" };

export default function Page() {
  return <AskPage />;
}
