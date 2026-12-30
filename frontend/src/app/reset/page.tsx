import type { Metadata } from "next";
import { ResetForm } from "@/components/auth/link-forms";

export const metadata: Metadata = { title: "New password | Selnum" };

export default function Page() {
  return <ResetForm />;
}
