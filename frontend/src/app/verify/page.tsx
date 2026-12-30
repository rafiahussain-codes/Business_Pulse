import type { Metadata } from "next";
import { VerifyForm } from "@/components/auth/link-forms";

export const metadata: Metadata = { title: "Confirm your email | Selnum" };

export default function Page() {
  return <VerifyForm />;
}
