import Link from "next/link";
import type { ReactNode } from "react";

/** The frame of every sign-in page. */
export function AuthShell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-[440px] flex-col justify-center gap-6 px-5 py-10">
      <Link href="/" className="text-xl font-bold tracking-[-0.02em]">
        Selnum
      </Link>
      <h1 className="text-[32px]">{title}</h1>
      {children}
    </main>
  );
}
