import { api } from "./api";
import { getPreference } from "./preferences";
import type { SalesFile } from "./report";

/** Sends a sales file to be checked and calculated. */
export function uploadSalesFile(file: File): Promise<SalesFile> {
  const form = new FormData();
  form.append("file", file);
  form.append("currency", getPreference("currency"));
  return api<SalesFile>("files", { method: "POST", body: form });
}
