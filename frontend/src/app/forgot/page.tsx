import type { Metadata } from "next";
import { ForgotForm } from "@/components/auth/link-forms";

export const metadata: Metadata = { title: "Forgot your password | Selnum" };

export default function Page() {
  return <ForgotForm />;
}
