"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { sendJson } from "@/lib/api";
import { CURRENCIES, usePreference } from "@/lib/preferences";
import { saveStore } from "@/lib/store";
import { DeleteSection } from "./delete-section";
import { FIELD } from "./form-styles";
import { PageHeader } from "./page-parts";
import { useReportState } from "./report-provider";

export function SettingsPage() {
  const { state, reload } = useReportState();
  const savedName = usePreference("storeName");
  const savedCurrency = usePreference("currency");
  const reportCurrency = state.status === "ready" ? state.report.currency : null;
  // Null means "not edited yet", so the saved value shows once the browser has read it.
  const [name, setName] = useState<string | null>(null);
  const [currency, setCurrency] = useState<string | null>(null);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [saving, setSaving] = useState(false);
  const shownCurrency = currency ?? reportCurrency ?? savedCurrency;

  async function save(event: FormEvent) {
    event.preventDefault();
    const newName = (name ?? savedName).trim();
    if (!newName) {
      setMessage({ text: "Enter a store name.", ok: false });
      return;
    }
    setSaving(true);
    try {
      if (reportCurrency && reportCurrency !== shownCurrency) {
        await sendJson("currency", { currency: shownCurrency }, { method: "PUT" });
        await reload();
      }
      await saveStore(newName, shownCurrency);
      setMessage({ text: "Saved", ok: true });
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "Please try again.", ok: false });
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <PageHeader title="Settings" />
      <form onSubmit={save} noValidate className="flex max-w-[520px] flex-col gap-[22px]">
        <label className="flex flex-col gap-[7px] font-medium">
          Store name
          <input
            type="text"
            autoComplete="off"
            maxLength={60}
            value={name ?? savedName}
            onChange={(event) => {
              setName(event.target.value);
              setMessage(null);
            }}
            className={FIELD}
          />
        </label>
        <label className="flex flex-col gap-[7px] font-medium">
          Currency
          <select
            value={shownCurrency}
            onChange={(event) => {
              setCurrency(event.target.value);
              setMessage(null);
            }}
            className={FIELD}
          >
            {CURRENCIES.map((code) => (
              <option key={code}>{code}</option>
            ))}
          </select>
          <span className="text-[15px] font-normal text-muted">Changes the label only. Amounts are not converted.</span>
        </label>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2.5">
          <Button type="submit" disabled={saving}>
            {saving ? "Saving…" : "Save changes"}
          </Button>
          <span role="status" className={`font-medium ${message?.ok ? "text-good" : "text-bad"}`}>
            {message?.text}
          </span>
        </div>
      </form>
      <DeleteSection />
    </>
  );
}
