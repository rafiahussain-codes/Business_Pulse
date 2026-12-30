import { useSyncExternalStore } from "react";

/** Kept in this browser until login exists. */
const DEFAULTS = { storeName: "My store", currency: "PKR" };
export const CURRENCIES = ["PKR", "USD", "EUR", "GBP"];

type Preference = keyof typeof DEFAULTS;

const CHANGED = "businesspulse-preference-changed";
const storageKey = (name: Preference) => `businesspulse-${name}`;

function subscribe(listener: () => void) {
  window.addEventListener(CHANGED, listener);
  window.addEventListener("storage", listener);
  return () => {
    window.removeEventListener(CHANGED, listener);
    window.removeEventListener("storage", listener);
  };
}

export function getPreference(name: Preference): string {
  return localStorage.getItem(storageKey(name)) ?? DEFAULTS[name];
}

export function usePreference(name: Preference): string {
  return useSyncExternalStore(
    subscribe,
    () => getPreference(name),
    () => DEFAULTS[name],
  );
}

/** Forgets what the last user of this browser saved, when someone signs in or out. */
export function clearPreferences() {
  for (const name of Object.keys(DEFAULTS)) localStorage.removeItem(storageKey(name as Preference));
}

export function savePreference(name: Preference, value: string) {
  localStorage.setItem(storageKey(name), value);
  window.dispatchEvent(new Event(CHANGED));
}
