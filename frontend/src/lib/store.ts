/** The store's name and currency belong to the account. The browser keeps a copy to show at once. */
import { api, sendJson } from "./api";
import { savePreference } from "./preferences";

type Store = { name: string; currency: string };

function keep(store: Store) {
  savePreference("storeName", store.name);
  savePreference("currency", store.currency);
}

/** Never fails: without it the browser's copy, or the usual values, are shown. */
export async function loadStore(): Promise<void> {
  try {
    keep(await api<Store>("store"));
  } catch {
    // The dashboard's own request reports a missing sign-in or a stopped service.
  }
}

export async function saveStore(name: string, currency: string): Promise<void> {
  keep(await sendJson<Store>("store", { name, currency }, { method: "PUT" }));
}
