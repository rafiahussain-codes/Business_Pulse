import type { Metadata } from "next";
import { AuthForm } from "@/components/auth/auth-form";

export const metadata: Metadata = { title: "Sign in | Selnum" };

export default function SignInPage() {
  return <AuthForm mode="signin" />;
}
