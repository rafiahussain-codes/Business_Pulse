"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { sendJson } from "@/lib/api";
import { clearPreferences } from "@/lib/preferences";
import { FIELD } from "./form-styles";

const CHOICES = {
  "delete-data": {
    button: "Delete my data",
    warning: "This deletes all your sales files, results and decisions. Your account stays. It cannot be undone.",
    after: "/dashboard",
  },
  delete: {
    button: "Delete my account",
    warning: "This deletes your account and everything in it. It cannot be undone.",
    after: "/",
  },
};

type Choice = keyof typeof CHOICES;

/** Each deletion says what goes, and asks for the password before it happens. */
export function DeleteSection() {
  const [choice, setChoice] = useState<Choice | null>(null);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function open(next: Choice | null) {
    setChoice(next);
    setPassword("");
    setError("");
  }

  async function confirm(event: FormEvent) {
    event.preventDefault();
    if (!choice) return;
    setBusy(true);
    setError("");
    try {
      await sendJson(`account/${choice}`, { password });
      clearPreferences();
      // A full page load, so deleted results do not stay on screen.
      window.location.assign(CHOICES[choice].after);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Please try again.");
      setBusy(false);
    }
  }

  return (
    <section className="mt-6 flex max-w-[520px] flex-col gap-3.5 border-t border-line-strong pt-6">
      <h2 className="text-2xl">Your data</h2>
      <p className="text-muted">
        Read how it is kept on the{" "}
        <Link href="/privacy" className="font-medium text-brand">
          privacy page
        </Link>
        .
      </p>
      {choice ? (
        <form onSubmit={confirm} className="flex flex-col gap-3.5">
          <p className="font-medium text-bad">{CHOICES[choice].warning}</p>
          <label className="flex flex-col gap-[7px] font-medium">
            Your password
            <input
              type="password"
              required
              autoComplete="current-password"
              maxLength={128}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className={FIELD}
            />
          </label>
          <p role="alert" className="font-medium text-bad empty:hidden">
            {error}
          </p>
          <div className="flex flex-wrap gap-2.5">
            <Button type="submit" disabled={busy}>
              {busy ? "Deleting…" : CHOICES[choice].button}
            </Button>
            <Button variant="soft" onClick={() => open(null)} disabled={busy}>
              Keep it
            </Button>
          </div>
        </form>
      ) : (
        <div className="flex flex-wrap gap-2.5">
          {(Object.keys(CHOICES) as Choice[]).map((key) => (
            <Button key={key} variant="soft" onClick={() => open(key)}>
              {CHOICES[key].button}
            </Button>
          ))}
        </div>
      )}
    </section>
  );
}
