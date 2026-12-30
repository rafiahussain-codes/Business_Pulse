"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { FIELD } from "@/components/dashboard/form-styles";
import { Button } from "@/components/ui/button";
import { sendJson } from "@/lib/api";
import { AuthShell } from "./auth-shell";

/** The one-time code in the link from the email. It stays after "#", so no server logs it. */
const linkToken = () => window.location.hash.slice(1);

/** Runs one request and keeps what to show about it. */
function useSubmit(send: () => Promise<string>) {
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      setDone(await send());
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return { submit, error, done, busy };
}

function Problem({ text }: { text: string }) {
  return (
    <p role="alert" className="font-medium text-bad empty:hidden">
      {text}
    </p>
  );
}

const SIGN_IN = (
  <Link href="/signin" className="font-medium text-brand">
    Sign in
  </Link>
);

export function VerifyForm() {
  const { submit, error, busy } = useSubmit(async () => {
    await sendJson("auth/verify", { token: linkToken() });
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- start the dashboard fresh.
    window.location.assign("/dashboard");
    return "";
  });

  return (
    <AuthShell title="Confirm your email">
      <form onSubmit={submit} className="flex flex-col gap-[18px]">
        <p className="text-muted">Press the button to finish creating your account.</p>
        <Problem text={error} />
        <Button type="submit" disabled={busy}>
          {busy ? "Please wait…" : "Confirm my email"}
        </Button>
      </form>
      <p className="text-muted">Link not working? {SIGN_IN} and we send a new one.</p>
    </AuthShell>
  );
}

export function ForgotForm() {
  const [email, setEmail] = useState("");
  const { submit, error, done, busy } = useSubmit(
    async () => (await sendJson<{ message: string }>("auth/forgot", { email })).message,
  );

  return (
    <AuthShell title="Forgot your password?">
      {done ? (
        <p role="status">{done}</p>
      ) : (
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
          <Problem text={error} />
          <Button type="submit" disabled={busy}>
            {busy ? "Please wait…" : "Send me a link"}
          </Button>
        </form>
      )}
      <p className="text-muted">Remembered it? {SIGN_IN}</p>
    </AuthShell>
  );
}

export function ResetForm() {
  const [password, setPassword] = useState("");
  const { submit, error, done, busy } = useSubmit(async () => {
    await sendJson("auth/reset", { token: linkToken(), password });
    return "Your password is changed. You are signed out on every device.";
  });

  return (
    <AuthShell title="Choose a new password">
      {done ? (
        <p role="status">
          {done} {SIGN_IN}
        </p>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-[18px]">
          <label className="flex flex-col gap-[7px] font-medium">
            New password
            <input
              type="password"
              required
              autoComplete="new-password"
              minLength={8}
              maxLength={128}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className={FIELD}
            />
            <span className="text-[15px] font-normal text-muted">At least 8 characters.</span>
          </label>
          <Problem text={error} />
          <Button type="submit" disabled={busy}>
            {busy ? "Please wait…" : "Save new password"}
          </Button>
        </form>
      )}
    </AuthShell>
  );
}
