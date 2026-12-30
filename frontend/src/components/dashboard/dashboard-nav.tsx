"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, sendJson } from "@/lib/api";
import { clearPreferences, usePreference } from "@/lib/preferences";

const PAGES = [
  { href: "/dashboard", label: "Overview" },
  { href: "/dashboard/problems", label: "Problems" },
  { href: "/dashboard/what-if", label: "What if" },
  { href: "/dashboard/decisions", label: "Decisions" },
  { href: "/dashboard/ask", label: "Ask" },
  { href: "/dashboard/files", label: "Files" },
  { href: "/dashboard/settings", label: "Settings" },
];

async function signOut() {
  await sendJson("auth/signout", {});
  clearPreferences();
  // A full page load, so none of this user's results stay in memory.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load clears the old user's data.
  window.location.assign("/");
}

/** Left menu on a computer, a wrapping menu on top on a phone. */
export function DashboardNav() {
  const path = usePathname();
  const storeName = usePreference("storeName");
  const [admin, setAdmin] = useState(false);

  useEffect(() => {
    api<{ admin: boolean }>("admin/me")
      .then((reply) => setAdmin(reply.admin))
      .catch(() => setAdmin(false));
  }, []);

  return (
    <aside className="flex flex-col gap-2.5 bg-tint px-4 pt-3.5 pb-2.5 lg:sticky lg:top-0 lg:h-dvh lg:w-[236px] lg:shrink-0 lg:gap-7 lg:overflow-y-auto lg:px-3.5 lg:py-6">
      <Link href="/" className="px-3.5 text-xl font-bold tracking-[-0.02em]">
        Selnum
      </Link>
      <nav aria-label="Dashboard" className="flex flex-wrap gap-1 lg:flex-col">
        {PAGES.map(({ href, label }) => {
          const current = path === href;
          return (
            <Link
              key={href}
              href={href}
              aria-current={current ? "page" : undefined}
              className={`flex min-h-[46px] items-center rounded-[10px] px-3 text-base font-medium whitespace-nowrap transition-colors lg:px-3.5 ${
                current ? "bg-brand text-white hover:text-white" : "hover:bg-line"
              }`}
            >
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="flex flex-col items-start gap-1.5 px-3.5 lg:mt-auto">
        <b className="hidden text-[15px] wrap-anywhere lg:block">{storeName}</b>
        {admin && (
          <Link href="/admin" className="text-[15px] font-medium text-brand">
            Admin
          </Link>
        )}
        <button type="button" onClick={() => void signOut()} className="text-[15px] font-medium text-brand">
          Sign out
        </button>
      </div>
    </aside>
  );
}
