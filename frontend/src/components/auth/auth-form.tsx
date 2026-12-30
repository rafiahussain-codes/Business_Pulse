"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { FIELD } from "@/components/dashboard/form-styles";
import { Button } from "@/components/ui/button";
import { sendJson } from "@/lib/api";
import { takeFile } from "@/lib/pending-file";
import { clearPreferences } from "@/lib/preferences";
import { loadStore } from "@/lib/store";
import { uploadSalesFile } from "@/lib/upload";
import { AuthShell } from "./auth-shell";

const WORDS = {
  signin: {
    title: "Sign in",
    button: "Sign in",
    other: "New here?",
    otherHref: "/signup",
    otherLink: "Create an account",
  },
  signup: {
    title: "Create your account",
    button: "Create account",
    other: "Already have an account?",
    otherHref: "/signin",
    otherLink: "Sign in",
  },
};

/** Sends the file chosen before signing in, then says which page to open. */
async function nextPage(): Promise<string> {
  const file = takeFile();
  if (!file) return "/dashboard";
  // The upload uses the account's own currency.
  await loadStore();
  try {
    const { id, check } = await uploadSalesFile(file);
    return check.status === "blocked" ? `/dashboard/files?show=${id}` : "/dashboard";
  } catch {
    // Signed in, but the file did not go through: the Files page takes it again.
    return "/dashboard/files";
  }
}

export function AuthForm({ mode }: { mode: keyof typeof WORDS }) {
  const words = WORDS[mode];
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checkEmail, setCheckEmail] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const reply = await sendJson<{ verify?: boolean }>(`auth/${mode}`, { email, password });
      clearPreferences();
      if (reply.verify) {
        setCheckEmail(true);
        return;
      }
      // A full page load, so nothing from an earlier user stays on screen.
      window.location.assign(await nextPage());
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Please try again.");
      setBusy(false);
    }
  }

  if (checkEmail) {
    return (
      <AuthShell title="Check your email">
        <p role="status">We sent a link to {email}. Open it to finish, then add your sales file.</p>
        <Link href="/signin" className="font-medium text-brand">
          Sign in
        </Link>
      </AuthShell>
    );
  }

  return (
    <AuthShell title={words.title}>
      <form onSubmit={submit} className="flex flex-col gap-[18px]">
        <label className="flex flex-col gap-[7px] font-medium">
          Email
          <input
            type="email"
            required
            autoComplete="email"
            maxLength={254}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className={FIELD}
          />
        </label>
        <label className="flex flex-col gap-[7px] font-medium">
          Password
          <input
            type="password"
            required
            autoComplete={mode === "signup" ? "new-password" : "current-password"}
            minLength={mode === "signup" ? 8 : undefined}
            maxLength={128}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className={FIELD}
          />
          {mode === "signup" && <span className="text-[15px] font-normal text-muted">At least 8 characters.</span>}
        </label>
        <p role="alert" className="font-medium text-bad empty:hidden">
          {error}
        </p>
        <Button type="submit" disabled={busy}>
          {busy ? "Please wait…" : words.button}
        </Button>
      </form>
      <p className="text-muted">
        {words.other}{" "}
        <Link href={words.otherHref} className="font-medium text-brand">
          {words.otherLink}
        </Link>
      </p>
      <p className="text-[15px] text-muted">
        {mode === "signin" && (
          <>
            <Link href="/forgot" className="font-medium text-brand">
              Forgot password?
            </Link>
            {" · "}
          </>
        )}
        <Link href="/privacy" className="font-medium text-brand">
          Privacy
        </Link>
      </p>
    </AuthShell>
  );
}
